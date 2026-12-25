package main

import (
	"bytes"
	"crypto/sha256"
	"crypto/tls"
	"crypto/x509"
	_ "embed"
	"encoding/json"
	"fmt"
	"golang.org/x/crypto/ssh"
	"io"
	"net"
	"net/http"
	"net/netip"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

func admin(r Request) (any, error) {
	if !hostOK(r.Host) || r.Token == "" || r.Port < 1 || r.Port > 65535 || !strings.HasPrefix(r.Pin, "sha256/") {
		return nil, fail("Нужны адрес, порт, токен и отпечаток сертификата")
	}
	path := "/admin/passwords"
	method := "POST"
	v := url.Values{}
	switch r.Action {
	case "list":
		method = "GET"
	case "create", "update":
		if r.Devices < 1 || r.Devices > 1000 || r.Days < 0 || r.Days > 365 || r.Action == "create" && r.Days == 0 {
			return nil, fail("Срок 1–365 дней, устройств 1–1000")
		}
		v.Set("label", r.Label)
		v.Set("max_devices", strconv.Itoa(r.Devices))
		if r.Days > 0 {
			v.Set("days", strconv.Itoa(r.Days))
		}
	case "activate", "deactivate":
	default:
		return nil, fail("Операция недоступна")
	}
	if r.Action != "list" && r.Action != "create" {
		if r.Password == "" {
			return nil, fail("Нет идентификатора доступа")
		}
		v.Set("password", r.Password)
		path += "/" + r.Action
	}
	req, e := http.NewRequest(method, "https://"+net.JoinHostPort(r.Host, strconv.Itoa(r.Port))+path, strings.NewReader(v.Encode()))
	if e != nil {
		return nil, e
	}
	req.Header.Set("Authorization", "Bearer "+r.Token)
	req.Header.Set("Content-Type", "application/x-www-form-urlencoded")
	// qWDTT uses self-signed certificates. Verify the pinned DER before sending any HTTP request.
	tr := &http.Transport{DisableKeepAlives: true, TLSClientConfig: &tls.Config{MinVersion: tls.VersionTLS12, InsecureSkipVerify: true, VerifyConnection: func(s tls.ConnectionState) error {
		if len(s.PeerCertificates) > 0 && pin(s.PeerCertificates[0]) == r.Pin {
			return nil
		}
		return fail("Сертификат VPS изменился. Проверьте сервер через SSH")
	}}}
	client := http.Client{Transport: tr, Timeout: 15 * time.Second, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	res, e := client.Do(req)
	if e != nil {
		return nil, e
	}
	defer res.Body.Close()
	if res.StatusCode/100 != 2 {
		return nil, fmt.Errorf("qWDTT API вернул HTTP %d", res.StatusCode)
	}
	if method == "POST" {
		return Result{"ok": true}, nil
	}
	var data struct {
		Passwords []map[string]any `json:"passwords"`
	}
	if e = json.NewDecoder(io.LimitReader(res.Body, 4<<20)).Decode(&data); e != nil {
		return nil, e
	}
	return data.Passwords, nil
}
func pin(c *x509.Certificate) string {
	h := sha256.Sum256(c.Raw)
	return "sha256/" + b64.EncodeToString(h[:])
}

//go:embed register.py
var registerScript string

var ifaceRE = regexp.MustCompile("^[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}$")

func remote(r Request) (any, error) {
	if !hostOK(r.Host) || r.SSH < 1 || r.SSH > 65535 || r.User == "" {
		return nil, fail("Проверьте параметры SSH")
	}
	addr := net.JoinHostPort(r.Host, strconv.Itoa(r.SSH))
	conn, e := net.DialTimeout("tcp", addr, 7*time.Second)
	if e != nil {
		return nil, e
	}
	defer conn.Close()
	conn.SetDeadline(time.Now().Add(18 * time.Second))
	fp := ""
	cfg := &ssh.ClientConfig{User: r.User, HostKeyCallback: func(_ string, _ net.Addr, k ssh.PublicKey) error {
		fp = ssh.FingerprintSHA256(k)
		if fp != r.Fingerprint {
			return fail("Проверьте отпечаток SSH")
		}
		return nil
	}}
	if strings.HasPrefix(r.Secret, "-----BEGIN") {
		k, err := ssh.ParsePrivateKey([]byte(r.Secret))
		if err != nil {
			return nil, fail("Нужен SSH-ключ без парольной фразы")
		}
		cfg.Auth = []ssh.AuthMethod{ssh.PublicKeys(k)}
	} else {
		cfg.Auth = []ssh.AuthMethod{ssh.Password(r.Secret)}
	}
	cc, ch, rq, e := ssh.NewClientConn(conn, addr, cfg)
	if fp != "" && r.Fingerprint == "" {
		return Result{"fingerprint": fp}, nil
	}
	if e != nil {
		return nil, e
	}
	cl := ssh.NewClient(cc, ch, rq)
	defer cl.Close()
	s, e := cl.NewSession()
	if e != nil {
		return nil, e
	}
	defer s.Close()
	cmd := "cat /etc/wdtt/admin.token && echo && openssl x509 -in /etc/wdtt/admin.crt -outform DER | base64 -w0"
	if r.Mode != "qWDTT" {
		if !ifaceRE.MatchString(r.Interface) {
			return nil, fail("Проверьте имя интерфейса")
		}
		tool := "wg"
		if r.Mode == "AWG" {
			tool = "awg"
		}
		cmd = tool + " show " + r.Interface + " public-key && " + tool + " show " + r.Interface + " listen-port && " + tool + " show " + r.Interface + " allowed-ips"
	}
	if r.User != "root" {
		cmd = "sudo -n sh -c '" + cmd + "'"
	}
	if r.Action == "register" {
		ip, e := netip.ParsePrefix(r.Address)
		if e != nil || !ip.Addr().Is4() || ip.Bits() != 32 || !key(r.Public) || !key(r.Label) || !ifaceRE.MatchString(r.Interface) || (r.Mode != "WG" && r.Mode != "AWG") {
			return nil, fail("Требуются два ключа и один адрес IPv4 /32")
		}
		tool := "wg"
		if r.Mode == "AWG" {
			tool = "awg"
		}
		cmd = "python3 - " + tool + " " + r.Interface + " " + r.Public + " " + r.Label + " " + ip.String()
		if r.User != "root" {
			cmd = "sudo -n " + cmd
		}
		s.Stdin = strings.NewReader(registerScript)
	}
	var out bytes.Buffer
	s.Stdout = &out
	if e = s.Run(cmd); e != nil {
		return nil, fail("Проверьте интерфейс, установку и права root или sudo без пароля")
	}
	if r.Action == "register" {
		if strings.TrimSpace(out.String()) != "OK" {
			return nil, fail(strings.TrimSpace(out.String()))
		}
		return true, nil
	}
	a := strings.Fields(out.String())
	if len(a) < 2 {
		return nil, fail("Неполный ответ VPS")
	}
	if r.Mode != "qWDTT" {
		if !key(a[0]) || !number(a[1], 1, 65535) {
			return nil, fail("Интерфейс не настроен")
		}
		return Result{"public": a[0], "port": a[1], "peers": strings.Join(a[2:], " ")}, nil
	}
	der, e := b64.DecodeString(a[1])
	if e != nil {
		return nil, e
	}
	cert, e := x509.ParseCertificate(der)
	if e != nil {
		return nil, e
	}
	return Result{"pin": pin(cert), "token": a[0]}, nil
}

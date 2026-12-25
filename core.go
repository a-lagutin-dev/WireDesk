package main

import (
	"crypto/ecdh"
	"crypto/rand"
	"encoding/base64"
	"errors"
	"fmt"
	"net"
	"net/netip"
	"regexp"
	"strconv"
	"strings"
)

type Request struct {
	Action, Name, Config, Mode, Host, User, Secret, Fingerprint, Pin, Token, Interface, Password, Label, Address, Public string
	SSH, Port, Days, Devices                                                                                             int
}
type Result map[string]any

var fail = errors.New
var b64 = base64.StdEncoding

func pair() (Result, error) {
	k, e := ecdh.X25519().GenerateKey(rand.Reader)
	if e != nil {
		return nil, e
	}
	return Result{"private": b64.EncodeToString(k.Bytes()), "public": b64.EncodeToString(k.PublicKey().Bytes())}, nil
}
func number(v string, lo, hi int) bool {
	n, e := strconv.Atoi(v)
	return e == nil && n >= lo && n <= hi
}
func key(v string) bool {
	b, e := b64.DecodeString(v)
	return e == nil && len(b) == 32 && b64.EncodeToString(b) == v && string(b) != strings.Repeat("\x00", 32)
}

var hostRE = regexp.MustCompile("^[a-zA-Z0-9][a-zA-Z0-9.-]*$")

func hostOK(s string) bool { return hostRE.MatchString(s) || net.ParseIP(s) != nil }
func validate(c, mode string) (string, error) {
	if mode != "WG" && mode != "AWG" {
		return "", fail("Выберите протокол")
	}
	if len(c) > 65536 || strings.ContainsRune(c, 0) {
		return "", fail("Недопустимый файл")
	}
	sec := ""
	seen := map[string]bool{}
	pub := ""
	for i, line := range strings.Split(c, "\n") {
		s := strings.TrimSpace(strings.SplitN(line, "#", 2)[0])
		if s == "" {
			continue
		}
		bad := fmt.Errorf("Строка %d. Проверьте раздел, параметр и значение", i+1)
		if s == "[Interface]" && sec == "" {
			sec = "i"
			continue
		}
		if s == "[Peer]" && sec == "i" {
			sec = "p"
			continue
		}
		k, v, ok := strings.Cut(s, "=")
		k = strings.ToLower(strings.TrimSpace(k))
		v = strings.TrimSpace(v)
		if !ok || seen[k] || v == "" || strings.ContainsAny(v, "\r\n") {
			return "", bad
		}
		seen[k] = true
		switch k {
		case "privatekey":
			if sec != "i" || !key(v) {
				return "", bad
			}
			raw, _ := b64.DecodeString(v)
			pr, _ := ecdh.X25519().NewPrivateKey(raw)
			pub = b64.EncodeToString(pr.PublicKey().Bytes())
		case "publickey", "presharedkey":
			if sec != "p" || !key(v) {
				return "", bad
			}
		case "address", "allowedips":
			if (k == "address" && sec != "i") || (k == "allowedips" && sec != "p") {
				return "", bad
			}
			for _, a := range strings.Split(v, ",") {
				if _, e := netip.ParsePrefix(strings.TrimSpace(a)); e != nil {
					return "", bad
				}
			}
		case "dns":
			for _, a := range strings.Split(v, ",") {
				if sec != "i" || !hostOK(strings.TrimSpace(a)) {
					return "", bad
				}
			}
		case "mtu", "listenport":
			if sec != "i" || !number(v, 1, 65535) {
				return "", bad
			}
		case "persistentkeepalive":
			if sec != "p" || !number(v, 0, 65535) {
				return "", bad
			}
		case "endpoint":
			h, p, e := net.SplitHostPort(v)
			if sec != "p" || e != nil || !hostOK(h) || !number(p, 1, 65535) {
				return "", bad
			}
		case "jc", "jmin", "jmax", "s1", "s2", "s3", "s4", "h1", "h2", "h3", "h4", "i1", "i2", "i3", "i4", "i5":
			if mode != "AWG" || sec != "i" {
				return "", bad
			}
		default:
			return "", bad
		}
	}
	for _, f := range strings.Fields("privatekey address publickey endpoint allowedips") {
		if !seen[f] {
			return "", fail("Отсутствует поле " + f)
		}
	}
	return pub, nil
}

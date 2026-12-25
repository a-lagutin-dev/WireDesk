package main

import (
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"strconv"
	"strings"
	"testing"
)

func TestProfile(t *testing.T) {
	a, _ := pair()
	b, _ := pair()
	c := "[Interface]\nPrivateKey = " + a["private"].(string) + "\nAddress = 10.1.1.3/32\n[Peer]\nPublicKey = " + b["public"].(string) + "\nEndpoint = example.org:51820\nAllowedIPs = 0.0.0.0/0, ::/0"
	p, e := validate(c, "WG")
	if e != nil || p != a["public"] {
		t.Fatal(e)
	}
	for _, v := range []string{"\nPostUp = bad", "\nAddress = invalid", "\n[Peer]", "\nJc = 5", "\nUnknown = abc"} {
		if _, e = validate(c+v, "WG"); e == nil {
			t.Fatal(v)
		}
	}
	if _, e = validate(strings.Replace(c, "[Peer]", "Jc = 4\n[Peer]", 1), "AWG"); e != nil {
		t.Fatal(e)
	}
	if key(a["public"].(string) + "\n") {
		t.Fatal("noncanonical key")
	}
}
func TestAdmin(t *testing.T) {
	count := 0
	srv := httptest.NewTLSServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		count++
		if r.Header.Get("Authorization") != "Bearer test" {
			t.Error("auth")
		}
		if r.Method == "GET" {
			io.WriteString(w, `{"passwords":[{"label":"demo"}]}`)
			return
		}
		if r.URL.Path != "/admin/passwords/update" || r.FormValue("password") != "a" || r.FormValue("days") != "" {
			t.Error("update")
		}
	}))
	defer srv.Close()
	host, ps, _ := net.SplitHostPort(srv.Listener.Addr().String())
	port, _ := strconv.Atoi(ps)
	r := Request{Host: host, Port: port, Token: "test", Pin: pin(srv.Certificate()), Action: "list"}
	v, e := admin(r)
	if e != nil || len(v.([]map[string]any)) != 1 {
		t.Fatal(e)
	}
	r.Action = "update"
	r.Devices = 2
	r.Password = "a"
	if _, e = admin(r); e != nil {
		t.Fatal(e)
	}
	r.Pin = "sha256/wrong"
	if _, e = admin(r); e == nil || count != 2 {
		t.Fatal("pin")
	}
}
func TestLocal(t *testing.T) {
	l, _ := net.Listen("tcp4", "127.0.0.1:0")
	s := serve(l, "abc")
	defer s.Close()
	url := "http://" + l.Addr().String()
	for _, a := range []struct {
		origin, token string
		status        int
	}{{url, "", 403}, {"https://example.com", "abc", 403}, {url, "abc", 200}} {
		r, _ := http.NewRequest("POST", url+"/api", strings.NewReader(`{"Action":"keys"}`))
		r.Header.Set("Origin", a.origin)
		r.Header.Set("X-Desk", a.token)
		resp, e := http.DefaultClient.Do(r)
		if e != nil {
			t.Fatal(e)
		}
		resp.Body.Close()
		if resp.StatusCode != a.status {
			t.Error(resp.StatusCode)
		}
	}
}

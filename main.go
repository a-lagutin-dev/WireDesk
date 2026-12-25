package main

import (
	"crypto/rand"
	_ "embed"
	"encoding/hex"
	"encoding/json"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"sync"
	"time"
)

//go:embed index.html
var page string
var home string
var lock sync.Mutex

func nonce() string { b := make([]byte, 24); rand.Read(b); return hex.EncodeToString(b) }
func store(name string, b []byte) error {
	data, e := protect(b, false)
	if e != nil {
		return e
	}
	p := filepath.Join(home, name)
	f, e := os.CreateTemp(home, "wd")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	_, e = f.Write(data)
	err := f.Close()
	if e != nil {
		return e
	}
	if err != nil {
		return err
	}
	return os.Rename(f.Name(), p)
}
func read(name string) ([]byte, error) {
	data, e := os.ReadFile(filepath.Join(home, name))
	if e != nil {
		return nil, e
	}
	return protect(data, true)
}
func handle(r Request) (any, error) {
	switch r.Action {
	case "keys":
		return pair()
	case "check":
		return validate(r.Config, r.Mode)
	case "ssh", "register":
		return remote(r)
	case "load":
		b, e := read("vault")
		if os.IsNotExist(e) {
			return Result{"profiles": []int{}, "servers": []int{}}, nil
		}
		return json.RawMessage(b), e
	case "save":
		if !json.Valid([]byte(r.Config)) {
			return nil, fail("Ошибка формата данных")
		}
		return true, store("vault", []byte(r.Config))
	case "export":
		if _, e := validate(r.Config, r.Mode); e != nil {
			return nil, e
		}
		path := filepath.Join(home, "WD"+nonce()[:10]+".conf")
		return path, os.WriteFile(path, []byte(r.Config), 0600)
	case "status":
		return status(), nil
	case "start", "stop":
		return tunnel(r)
	default:
		return admin(r)
	}
}
func serve(l net.Listener, token string) *http.Server {
	origin := "http://" + l.Addr().String()
	srv := &http.Server{ReadHeaderTimeout: 4 * time.Second, ReadTimeout: 10 * time.Second, Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
		if r.Host == l.Addr().String() && r.URL.Path == "/" && r.Method == "GET" {
			w.Header().Set("Content-Type", "text/html; charset=utf-8")
			w.Write([]byte(page))
			return
		}
		if r.Host != l.Addr().String() || r.Method != "POST" || r.URL.Path != "/api" || r.Header.Get("Origin") != origin || r.Header.Get("X-Desk") != token {
			http.Error(w, "Forbidden", 403)
			return
		}
		var q Request
		if json.NewDecoder(http.MaxBytesReader(w, r.Body, 8<<20)).Decode(&q) != nil {
			http.Error(w, "Проверьте размер и формат данных", 400)
			return
		}
		lock.Lock()
		defer lock.Unlock()
		data, e := handle(q)
		if e != nil {
			http.Error(w, e.Error(), 400)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(data)
	})}
	go srv.Serve(l)
	return srv
}
func main() {
	dir, e := os.UserCacheDir()
	if e != nil {
		panic(e)
	}
	home = filepath.Join(dir, "WireDesk")
	if e = os.MkdirAll(home, 0700); e != nil {
		panic(e)
	}
	if len(os.Args) > 1 {
		helper()
		return
	}
	l, e := net.Listen("tcp4", "127.0.0.1:0")
	if e != nil {
		panic(e)
	}
	token := nonce()
	s := serve(l, token)
	defer s.Close()
	window("http://" + l.Addr().String() + "/#" + token)
}

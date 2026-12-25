package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
	view "github.com/jchv/go-webview2"
	"golang.org/x/sys/windows"
	"golang.org/x/sys/windows/svc"
	"golang.org/x/sys/windows/svc/mgr"
	"net"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

func wide(v string) *uint16 { return windows.StringToUTF16Ptr(v) }
func alert(s string)        { windows.MessageBox(0, wide(s), wide("WireDesk"), 16) }
func window(url string) {
	w := view.NewWithOptions(view.WebViewOptions{DataPath: filepath.Join(home, "WebView"), AutoFocus: true, WindowOptions: view.WindowOptions{Title: "WireDesk   ·   0.2", Width: 1160, Height: 790, Center: true}})
	if w == nil {
		alert("Установите Microsoft Edge WebView2 Runtime")
		return
	}
	defer w.Destroy()
	w.Navigate(url)
	w.Run()
}
func protect(data []byte, decode bool) ([]byte, error) {
	if len(data) == 0 {
		return nil, fail("Пустое хранилище")
	}
	in := windows.DataBlob{Size: uint32(len(data)), Data: &data[0]}
	var out windows.DataBlob
	var e error
	if decode {
		e = windows.CryptUnprotectData(&in, nil, nil, 0, nil, 1, &out)
	} else {
		e = windows.CryptProtectData(&in, nil, nil, 0, nil, 1, &out)
	}
	if e != nil {
		return nil, e
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	return append([]byte{}, unsafe.Slice(out.Data, out.Size)...), nil
}
func status() Result {
	out := Result{}
	ifs, _ := net.Interfaces()
	for _, m := range []string{"WG", "AWG"} {
		out[m] = len(engines[m].exe) > 0 && len(engines[m].dll) > 0
		for _, i := range ifs {
			if strings.EqualFold(i.Name, "WD"+m) {
				out["active"] = m
			}
		}
	}
	return out
}
func tunnel(r Request) (any, error) {
	if r.Mode != "WG" && r.Mode != "AWG" {
		return nil, fail("Недопустимый режим")
	}
	if r.Action == "start" {
		if _, e := validate(r.Config, r.Mode); e != nil {
			return nil, e
		}
		if status()["active"] != nil {
			return nil, fail("Сначала отключите туннель")
		}
	}
	id := nonce()
	raw, _ := json.Marshal(Request{Action: r.Action, Mode: r.Mode, Config: r.Config})
	if e := store(id, raw); e != nil {
		return nil, e
	}
	defer os.Remove(filepath.Join(home, id))
	self, e := os.Executable()
	if e != nil {
		return nil, e
	}
	if e = windows.ShellExecute(0, wide("runas"), wide(self), wide(id), nil, 1); e != nil {
		return nil, e
	}
	for i := 0; i < 200; i++ {
		time.Sleep(300 * time.Millisecond)
		p := filepath.Join(home, id+".result")
		if b, err := os.ReadFile(p); err == nil && len(b) > 0 {
			os.Remove(p)
			if string(b) != "ok" {
				return nil, fail(string(b))
			}
			return true, nil
		}
	}
	return nil, fail("Нет ответа службы. Проверьте права и состояние туннеля")
}
func helper() {
	if len(os.Args) != 2 || !windows.GetCurrentProcessToken().IsElevated() {
		return
	}
	id := os.Args[1]
	if len(id) != 48 || strings.Trim(id, "0123456789abcdef") != "" {
		return
	}
	raw, e := read(id)
	if e != nil {
		alert("Подтвердите запуск от той же учётной записи Windows")
		return
	}
	var r Request
	if json.Unmarshal(raw, &r) != nil {
		return
	}
	msg := "ok"
	if e = apply(r); e != nil {
		msg = e.Error()
	}
	f, err := os.OpenFile(filepath.Join(home, id+".result"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err == nil {
		f.WriteString(msg)
		f.Close()
	}
}

//go:embed build/wg.exe
var wgHost []byte

//go:embed build/awg.exe
var awgHost []byte

//go:embed build/wireguard.dll
var wgNT []byte

//go:embed build/wintun.dll
var wintun []byte

type engine struct {
	name, driver string
	exe, dll     []byte
}

var engines = map[string]engine{
	"WG":  {"WireGuardTunnel$WDWG", "wireguard.dll", wgHost, wgNT},
	"AWG": {"AmneziaWGTunnel$WDAWG", "wintun.dll", awgHost, wintun},
}

func waitState(s *mgr.Service, want svc.State) error {
	for i := 0; i < 100; i++ {
		state, err := s.Query()
		if err != nil {
			return err
		}
		if state.State == want {
			return nil
		}
		if want == svc.Running && state.State == svc.Stopped {
			return fmt.Errorf("Служба остановлена. Код Windows %d, код движка %d", state.Win32ExitCode, state.ServiceSpecificExitCode)
		}
		time.Sleep(150 * time.Millisecond)
	}
	return fail("Служба не ответила вовремя")
}
func stopService(s *mgr.Service) error {
	state, e := s.Query()
	if e != nil {
		return e
	}
	if state.State != svc.Stopped {
		if state.State != svc.StopPending {
			if _, e = s.Control(svc.Stop); e != nil && e != windows.ERROR_SERVICE_NOT_ACTIVE {
				return e
			}
		}
		if e = waitState(s, svc.Stopped); e != nil {
			return e
		}
	}
	return s.Delete()
}
func clearFiles(dir, mode string) error {
	attr, err := windows.GetFileAttributes(wide(dir))
	if err == windows.ERROR_FILE_NOT_FOUND || err == windows.ERROR_PATH_NOT_FOUND {
		return nil
	}
	if err != nil {
		return err
	}
	if attr&windows.FILE_ATTRIBUTE_REPARSE_POINT != 0 {
		return fail("Недопустимый путь службы")
	}
	for _, name := range []string{"WD" + mode + ".conf", "log.bin", engines[mode].driver, "service.exe"} {
		path := filepath.Join(dir, name)
		for i := 0; i < 30; i++ {
			err = os.Remove(path)
			if err == nil || os.IsNotExist(err) {
				break
			}
			time.Sleep(100 * time.Millisecond)
		}
		if err != nil && !os.IsNotExist(err) {
			return err
		}
	}
	return os.Remove(dir)
}
func apply(r Request) error {
	host, ok := engines[r.Mode]
	if !ok {
		return fail("Неверный протокол")
	}
	root, err := windows.KnownFolderPath(windows.FOLDERID_ProgramFiles, windows.KF_FLAG_DEFAULT)
	if err != nil {
		return err
	}
	dir := filepath.Join(root, "WireDesk-Active-"+r.Mode)
	exe := filepath.Join(dir, "service.exe")
	m, err := mgr.Connect()
	if err != nil {
		return err
	}
	defer m.Disconnect()
	if r.Action == "stop" {
		s, e := m.OpenService(host.name)
		if e == windows.ERROR_SERVICE_DOES_NOT_EXIST {
			return clearFiles(dir, r.Mode)
		}
		if e != nil {
			return e
		}
		defer s.Close()
		c, e := s.Config()
		if e != nil {
			return e
		}
		if !strings.EqualFold(c.BinaryPathName, syscall.EscapeArg(exe)) {
			return fail("Эта служба принадлежит другой установке. Остановите её в исходном клиенте")
		}
		if e = stopService(s); e != nil {
			return e
		}
		return clearFiles(dir, r.Mode)
	}
	if r.Action != "start" {
		return fail("Неверная команда")
	}
	if _, err = validate(r.Config, r.Mode); err != nil {
		return err
	}
	for _, item := range engines {
		existing, e := m.OpenService(item.name)
		if e == nil {
			existing.Close()
			return fail("Уже есть служба " + item.name + ". Сначала отключите её")
		}
		if e != windows.ERROR_SERVICE_DOES_NOT_EXIST {
			return e
		}
	}
	sd, err := windows.SecurityDescriptorFromString("D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)")
	if err != nil {
		return err
	}
	sa := windows.SecurityAttributes{SecurityDescriptor: sd}
	sa.Length = uint32(unsafe.Sizeof(sa))
	if err = windows.CreateDirectory(wide(dir), &sa); err != nil {
		if err == windows.ERROR_ALREADY_EXISTS {
			return fail("Остались файлы службы. Нажмите «Отключить» в разделе «Компоненты»")
		}
		return err
	}
	cleanup := true
	defer func() {
		if cleanup {
			clearFiles(dir, r.Mode)
		}
	}()
	for name, data := range map[string][]byte{"service.exe": host.exe, host.driver: host.dll, "WD" + r.Mode + ".conf": []byte(r.Config)} {
		if err = os.WriteFile(filepath.Join(dir, name), data, 0600); err != nil {
			return err
		}
	}
	cfg := mgr.Config{ServiceType: windows.SERVICE_WIN32_OWN_PROCESS, StartType: mgr.StartAutomatic, ErrorControl: mgr.ErrorNormal, Dependencies: []string{"Nsi", "TcpIp"}, DisplayName: "WireDesk · WD" + r.Mode, SidType: windows.SERVICE_SID_TYPE_UNRESTRICTED}
	s, err := m.CreateService(host.name, exe, cfg)
	if err != nil {
		return err
	}
	defer s.Close()
	cleanup = false
	if err = s.Start(); err == nil {
		err = waitState(s, svc.Running)
	}
	if err != nil {
		if stopErr := stopService(s); stopErr != nil {
			return fmt.Errorf("%w. Проверьте службу в разделе «Компоненты»: %v", err, stopErr)
		}
		cleanup = true
	}
	return err
}

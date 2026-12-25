// WireDesk service host. Only SCM starts this binary from a protected folder.
package main

import (
	"github.com/amnezia-vpn/amneziawg-windows/v3/conf"
	"github.com/amnezia-vpn/amneziawg-windows/v3/tunnel"
	"golang.org/x/sys/windows/svc"
	"os"
	"path/filepath"
)

func main() {
	service, err := svc.IsWindowsService()
	if err != nil || !service {
		os.Exit(1)
	}
	exe, err := os.Executable()
	if err != nil {
		os.Exit(1)
	}
	dir := filepath.Dir(exe)
	conf.PresetRootDirectory(dir)
	if tunnel.Run(filepath.Join(dir, "WDAWG.conf")) != nil {
		os.Exit(1)
	}
}

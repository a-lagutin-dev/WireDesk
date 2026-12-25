// WireDesk service host. Only SCM starts this binary from a protected folder.
package main

import (
	"golang.org/x/sys/windows/svc"
	"golang.zx2c4.com/wireguard/windows/conf"
	"golang.zx2c4.com/wireguard/windows/tunnel"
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
	if tunnel.Run(filepath.Join(dir, "WDWG.conf")) != nil {
		os.Exit(1)
	}
}

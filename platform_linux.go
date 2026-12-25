//go:build linux && uitest

package main

import (
	"fmt"
	"os"
)

func protect(data []byte, _ bool) ([]byte, error) { return data, nil }
func helper()                                     {}
func status() Result                              { return Result{"WG": false, "AWG": false} }
func tunnel(r Request) (any, error)               { return nil, fail("Только Windows") }
func window(url string) {
	home, _ = os.MkdirTemp("", "testwd")
	defer os.RemoveAll(home)
	fmt.Println(url)
	os.Stdin.Read(make([]byte, 1))
}

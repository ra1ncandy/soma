// Command replay decodes every file in the given directories and reports what happened:
//
//	go run ./cmd/replay corpus
package main

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"

	"rlelib/rle"
)

func try(data []byte) (res string) {
	defer func() {
		if r := recover(); r != nil {
			res = fmt.Sprintf("PANIC: %v", r)
		}
	}()
	out, err := rle.Decode(data)
	if err != nil {
		return "error: " + err.Error()
	}
	return fmt.Sprintf("ok out=%d", len(out))
}

func main() {
	var files []string
	for _, dir := range os.Args[1:] {
		m, _ := filepath.Glob(filepath.Join(dir, "*.bin"))
		files = append(files, m...)
	}
	sort.Strings(files)
	for _, f := range files {
		data, err := os.ReadFile(f)
		if err != nil {
			fmt.Println(f, err)
			continue
		}
		fmt.Printf("%s in=%d %s\n", filepath.Base(f), len(data), try(data))
	}
}

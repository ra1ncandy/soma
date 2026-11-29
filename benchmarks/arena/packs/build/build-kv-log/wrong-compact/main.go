package main

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"hash/crc32"
	"io"
	"os"
	"sort"
	"strings"
)

const magic = "KVL1\n"
const usage = "kv: usage: kv DB set KEY VALUE|get KEY|del KEY|list [PREFIX]|batch|stats|compact|verify"
const maxValue = 1048576

func die(code int, format string, a ...any) {
	fmt.Fprintf(os.Stderr, format+"\n", a...)
	os.Exit(code)
}

type op struct {
	del      bool
	key, val []byte
}

type store struct {
	data    map[string][]byte
	records int
	valid   int64
	size    int64
	torn    bool // a tail (or a partial magic) exists
}

func validKey(k []byte) bool { return len(k) >= 1 && len(k) <= 255 && bytes.IndexByte(k, '\n') < 0 }

func decodeOp(b []byte) (op, []byte, bool) {
	if len(b) < 5 || (b[0] != 'S' && b[0] != 'D') {
		return op{}, nil, false
	}
	kl := int(binary.BigEndian.Uint32(b[1:5]))
	rest := b[5:]
	if kl > len(rest) {
		return op{}, nil, false
	}
	o := op{del: b[0] == 'D', key: rest[:kl]}
	rest = rest[kl:]
	if o.del {
		return o, rest, true
	}
	if len(rest) < 4 {
		return op{}, nil, false
	}
	vl := int(binary.BigEndian.Uint32(rest[:4]))
	rest = rest[4:]
	if vl > len(rest) {
		return op{}, nil, false
	}
	o.val = rest[:vl]
	return o, rest[vl:], true
}

func decodePayload(p []byte) ([]op, bool) {
	if len(p) == 0 {
		return nil, false
	}
	switch p[0] {
	case 'S', 'D':
		o, rest, ok := decodeOp(p)
		if !ok || len(rest) != 0 {
			return nil, false
		}
		return []op{o}, true
	case 'B':
		if len(p) < 5 {
			return nil, false
		}
		n := int(binary.BigEndian.Uint32(p[1:5]))
		rest := p[5:]
		var ops []op
		for i := 0; i < n; i++ {
			o, r, ok := decodeOp(rest)
			if !ok {
				return nil, false
			}
			ops = append(ops, o)
			rest = r
		}
		if len(rest) != 0 {
			return nil, false
		}
		return ops, true
	}
	return nil, false
}

func load(path string) *store {
	st := &store{data: map[string][]byte{}}
	b, err := os.ReadFile(path)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return st
		}
		die(1, "kv: %v", err)
	}
	st.size = int64(len(b))
	if len(b) == 0 {
		return st
	}
	if len(b) < len(magic) {
		if !strings.HasPrefix(magic, string(b)) {
			die(2, "kv: not a kv file")
		}
		st.torn = true
		return st
	}
	if string(b[:len(magic)]) != magic {
		die(2, "kv: not a kv file")
	}
	off := len(magic)
	for off < len(b) {
		if len(b)-off < 8 {
			break
		}
		l := int(binary.BigEndian.Uint32(b[off:]))
		crc := binary.BigEndian.Uint32(b[off+4:])
		if l > len(b)-off-8 {
			break
		}
		p := b[off+8 : off+8+l]
		if crc32.ChecksumIEEE(p) != crc {
			break
		}
		ops, ok := decodePayload(p)
		if !ok {
			break
		}
		for _, o := range ops {
			if o.del {
				delete(st.data, string(o.key))
			} else {
				st.data[string(o.key)] = o.val
			}
		}
		st.records++
		off += 8 + l
	}
	st.valid = int64(off)
	st.torn = off < len(b)
	return st
}

func encodeOp(o op) []byte {
	var b bytes.Buffer
	if o.del {
		b.WriteByte('D')
	} else {
		b.WriteByte('S')
	}
	binary.Write(&b, binary.BigEndian, uint32(len(o.key)))
	b.Write(o.key)
	if !o.del {
		binary.Write(&b, binary.BigEndian, uint32(len(o.val)))
		b.Write(o.val)
	}
	return b.Bytes()
}

func record(payload []byte) []byte {
	var b bytes.Buffer
	binary.Write(&b, binary.BigEndian, uint32(len(payload)))
	binary.Write(&b, binary.BigEndian, crc32.ChecksumIEEE(payload))
	b.Write(payload)
	return b.Bytes()
}

func appendRecord(path string, st *store, rec []byte) {
	f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0o644)
	if err != nil {
		die(1, "kv: %v", err)
	}
	defer f.Close()
	if st.valid == 0 {
		if err := f.Truncate(0); err != nil {
			die(1, "kv: %v", err)
		}
		if _, err := f.WriteAt([]byte(magic), 0); err != nil {
			die(1, "kv: %v", err)
		}
		st.valid = int64(len(magic))
	} else if st.torn {
		if err := f.Truncate(st.valid); err != nil {
			die(1, "kv: %v", err)
		}
	}
	if _, err := f.WriteAt(rec, st.valid); err != nil {
		die(1, "kv: %v", err)
	}
	if err := f.Sync(); err != nil {
		die(1, "kv: %v", err)
	}
}

func sortedKeys(st *store, prefix string) []string {
	var keys []string
	for k := range st.data {
		if strings.HasPrefix(k, prefix) {
			keys = append(keys, k)
		}
	}
	sort.Strings(keys)
	return keys
}

func main() {
	args := os.Args[1:]
	if len(args) < 2 {
		die(2, usage)
	}
	path, cmd, rest := args[0], args[1], args[2:]
	switch cmd {
	case "set":
		if len(rest) != 2 {
			die(2, usage)
		}
		key, val := []byte(rest[0]), []byte(rest[1])
		if !validKey(key) {
			die(2, "kv: invalid key")
		}
		if rest[1] == "-" {
			var err error
			val, err = io.ReadAll(os.Stdin)
			if err != nil {
				die(1, "kv: %v", err)
			}
		}
		if len(val) > maxValue {
			die(2, "kv: value too large")
		}
		st := load(path)
		appendRecord(path, st, record(encodeOp(op{key: key, val: val})))
	case "get":
		if len(rest) != 1 {
			die(2, usage)
		}
		if !validKey([]byte(rest[0])) {
			die(2, "kv: invalid key")
		}
		st := load(path)
		v, ok := st.data[rest[0]]
		if !ok {
			die(1, "kv: key not found: %s", rest[0])
		}
		os.Stdout.Write(append(append([]byte{}, v...), '\n'))
	case "del":
		if len(rest) != 1 {
			die(2, usage)
		}
		if !validKey([]byte(rest[0])) {
			die(2, "kv: invalid key")
		}
		st := load(path)
		if _, ok := st.data[rest[0]]; !ok {
			die(1, "kv: key not found: %s", rest[0])
		}
		appendRecord(path, st, record(encodeOp(op{del: true, key: []byte(rest[0])})))
	case "list":
		if len(rest) > 1 {
			die(2, usage)
		}
		prefix := ""
		if len(rest) == 1 {
			prefix = rest[0]
		}
		st := load(path)
		var out bytes.Buffer
		for _, k := range sortedKeys(st, prefix) {
			out.WriteString(k + "\n")
		}
		os.Stdout.Write(out.Bytes())
	case "batch":
		if len(rest) != 0 {
			die(2, usage)
		}
		in, err := io.ReadAll(os.Stdin)
		if err != nil {
			die(1, "kv: %v", err)
		}
		var ops []op
		if len(in) > 0 {
			text := string(in)
			text = strings.TrimSuffix(text, "\n")
			for i, line := range strings.Split(text, "\n") {
				o, ok := parseLine(line)
				if !ok {
					die(2, "kv: batch line %d: invalid operation", i+1)
				}
				ops = append(ops, o)
			}
		}
		st := load(path)
		if len(ops) == 0 {
			return
		}
		var p bytes.Buffer
		p.WriteByte('B')
		binary.Write(&p, binary.BigEndian, uint32(len(ops)))
		for _, o := range ops {
			p.Write(encodeOp(o))
		}
		appendRecord(path, st, record(p.Bytes()))
	case "stats":
		if len(rest) != 0 {
			die(2, usage)
		}
		st := load(path)
		fmt.Printf("keys=%d records=%d valid=%d size=%d\n", len(st.data), st.records, st.valid, st.size)
	case "verify":
		if len(rest) != 0 {
			die(2, usage)
		}
		st := load(path)
		if st.torn {
			fmt.Printf("corrupt at offset %d\n", st.valid)
			os.Exit(1)
		}
		fmt.Println("ok")
	case "compact":
		if len(rest) != 0 {
			die(2, usage)
		}
		st := load(path)
		var out bytes.Buffer
		out.WriteString(magic)
		ks := sortedKeys(st, "")
		for i := len(ks) - 1; i >= 0; i-- {
			out.Write(record(encodeOp(op{key: []byte(ks[i]), val: st.data[ks[i]]})))
		}
		tmp := path + ".tmp"
		f, err := os.OpenFile(tmp, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, 0o644)
		if err != nil {
			die(1, "kv: %v", err)
		}
		if _, err := f.Write(out.Bytes()); err != nil {
			die(1, "kv: %v", err)
		}
		if err := f.Sync(); err != nil {
			die(1, "kv: %v", err)
		}
		f.Close()
		if err := os.Rename(tmp, path); err != nil {
			die(1, "kv: %v", err)
		}
	default:
		die(2, usage)
	}
}

func parseLine(line string) (op, bool) {
	switch {
	case strings.HasPrefix(line, "set "):
		rest := line[4:]
		key, val := rest, ""
		if i := strings.IndexByte(rest, ' '); i >= 0 {
			key, val = rest[:i], rest[i+1:]
		}
		if !validKey([]byte(key)) || len(val) > maxValue {
			return op{}, false
		}
		return op{key: []byte(key), val: []byte(val)}, true
	case strings.HasPrefix(line, "del "):
		key := line[4:]
		if !validKey([]byte(key)) || strings.Contains(key, " ") {
			return op{}, false
		}
		return op{del: true, key: []byte(key)}, true
	}
	return op{}, false
}

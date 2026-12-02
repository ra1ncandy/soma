package workspace

import (
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"sort"

	"github.com/ra1ncandy/soma/internal/store"
)

// ChangedPaths lists the files whose content differs between two checkpoints (added, removed or
// modified), sorted. Mode and mtime are ignored: only content counts as a change.
func ChangedPaths(a, b CheckpointManifest) []string {
	var out []string
	for p, fa := range a {
		if fb, ok := b[p]; !ok || fb.Blob != fa.Blob || fb.Size != fa.Size {
			out = append(out, p)
		}
	}
	for p := range b {
		if _, ok := a[p]; !ok {
			out = append(out, p)
		}
	}
	sort.Strings(out)
	return out
}

// RestoreFiles writes the named files from a checkpoint into dir, leaving everything else in dir
// as it is. Paths the checkpoint does not hold (or holds without content) are skipped and
// returned. Writes never pass through symlinks.
func RestoreFiles(blobs *store.BlobStore, dir, manifestHash string, paths []string) (missing []string, err error) {
	m, err := LoadCheckpoint(blobs, manifestHash)
	if err != nil {
		return nil, err
	}
	for _, rel := range paths {
		f, ok := m[rel]
		if !ok || f.Blob == "" {
			missing = append(missing, rel)
			continue
		}
		if err := refuseSymlinkTraversal(dir, rel); err != nil {
			return missing, err
		}
		data, err := blobs.Get(f.Blob)
		if err != nil {
			return missing, fmt.Errorf("restore %s: %w", rel, err)
		}
		target := filepath.Join(dir, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(target), 0o755); err != nil {
			return missing, err
		}
		mode := fs.FileMode(f.Mode)
		if mode == 0 {
			mode = 0o644
		}
		if err := os.WriteFile(target, data, mode); err != nil {
			return missing, err
		}
	}
	return missing, nil
}

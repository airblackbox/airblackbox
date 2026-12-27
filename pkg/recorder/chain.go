package recorder

import (
	"bytes"
	"crypto/hmac"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"io"
	"log"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
)

// genesisPrev seeds the chain, matching the Python SDK's
// trust.chain.AuditChain.GENESIS.
const genesisPrev = "genesis"

// lockName is the file writers in one directory lock, holding the chain head.
// The Python SDK uses the same one (trust/chain.py).
const lockName = ".air-chain.lock"

// EnableChaining turns on tamper-evident chaining for this writer. Every
// record written afterwards gets a chain_seq and a chain_hash computed as
//
//	HMAC-SHA256(key, prev_digest || canonical_json(record_without_chain_hash))
//
// which is the exact construction the Python SDK's trust layer writes and its
// replay/evidence verifiers check. If the runs directory already contains
// chained records, the chain resumes from the highest chain_seq so a gateway
// restart does not reset the chain.
//
// It returns the sequence number the chain resumed at (0 for a fresh chain).
func (w *Writer) EnableChaining(key string) (int64, error) {
	w.mu.Lock()
	defer w.mu.Unlock()

	w.key = []byte(key)
	w.prev = []byte(genesisPrev)
	w.seq = 0
	if err := w.resumeLocked(); err != nil {
		return 0, err
	}
	return w.seq, nil
}

// chainedRecords reads the chained records on disk in chain_seq order.
func (w *Writer) chainedRecords() ([]chained, error) {
	paths, err := filepath.Glob(filepath.Join(w.dir, "*.air.json"))
	if err != nil {
		return nil, err
	}

	var recs []chained

	for _, p := range paths {
		data, err := os.ReadFile(p)
		if err != nil {
			continue
		}
		dec := json.NewDecoder(bytes.NewReader(data))
		dec.UseNumber()
		var m map[string]interface{}
		if err := dec.Decode(&m); err != nil {
			continue
		}
		seqNum, ok := m["chain_seq"].(json.Number)
		if !ok {
			continue // unchained record: not part of the chain
		}
		seq, err := seqNum.Int64()
		if err != nil {
			continue
		}
		hash, _ := m["chain_hash"].(string)
		delete(m, "chain_hash")
		clean, err := canonicalValue(m)
		if err != nil {
			continue
		}
		recs = append(recs, chained{seq: seq, clean: clean, hash: hash})
	}
	sort.Slice(recs, func(i, j int) bool { return recs[i].seq < recs[j].seq })
	return recs, nil
}

// followOthers advances over records that other writers, such as the Python
// SDK's trust layers, added to this directory. head is the chain head the last
// writer left in the lock file.
//
// Only a record that links onto our own head moves it. Deleted or rewritten
// history never becomes the new starting point: the next record still points
// at the head that was removed, and verification reports the break.
func (w *Writer) followOthers(head string) error {
	if head == "" || head == hex.EncodeToString(w.prev) {
		return nil
	}
	recs, err := w.chainedRecords()
	if err != nil {
		return err
	}
	for _, rec := range recs {
		if rec.seq <= w.seq {
			continue
		}
		mac := hmac.New(sha256.New, w.key)
		mac.Write(w.prev)
		mac.Write(rec.clean)
		sum := mac.Sum(nil)
		if hex.EncodeToString(sum) != rec.hash {
			log.Printf("WARN: a record in %s does not continue its chain; it will not verify", w.dir)
			return nil
		}
		w.prev, w.seq = sum, rec.seq
	}
	return nil
}

// lockChain takes the lock that every writer in this directory shares and
// returns it with the head the last one left. A directory that cannot be
// locked is still recorded to, as by a single writer.
func (w *Writer) lockChain() (f *os.File, head string) {
	f, err := os.OpenFile(filepath.Join(w.dir, lockName), os.O_RDWR|os.O_CREATE, 0o600)
	if err != nil {
		return nil, ""
	}
	if err := lockFile(f); err != nil {
		f.Close()
		return nil, ""
	}
	data, _ := io.ReadAll(io.LimitReader(f, 1024))
	return f, strings.TrimSpace(string(data))
}

type chained struct {
	seq   int64
	clean []byte // canonical JSON without chain_hash
	hash  string
}

// resumeLocked walks existing chained records in chain_seq order and advances
// the writer's prev digest and sequence past them. It mirrors the Python
// verifier: the expected digest advances at every chained record, so a
// tampered historical record is still detectable by verification tools while
// new records continue the canonical chain.
func (w *Writer) resumeLocked() error {
	recs, err := w.chainedRecords()
	if err != nil {
		return err
	}
	for _, rec := range recs {
		mac := hmac.New(sha256.New, w.key)
		mac.Write(w.prev)
		mac.Write(rec.clean)
		w.prev = mac.Sum(nil)
		w.seq = rec.seq
	}
	return nil
}

// writeChained persists a record with chain_seq and chain_hash. Must only be
// called when chaining is enabled.
func (w *Writer) writeChained(r Record) error {
	w.mu.Lock()
	defer w.mu.Unlock()

	lock, head := w.lockChain()
	if lock != nil {
		defer lock.Close()
		if err := w.followOthers(head); err != nil {
			return err
		}
	}

	structJSON, err := json.Marshal(r)
	if err != nil {
		return err
	}
	dec := json.NewDecoder(bytes.NewReader(structJSON))
	dec.UseNumber()
	var m map[string]interface{}
	if err := dec.Decode(&m); err != nil {
		return err
	}

	// The hash covers everything except chain_hash itself, chain_seq included.
	delete(m, "chain_hash")
	m["chain_seq"] = json.Number(strconv.FormatInt(w.seq+1, 10))

	clean, err := canonicalValue(m)
	if err != nil {
		return err
	}
	mac := hmac.New(sha256.New, w.key)
	mac.Write(w.prev)
	mac.Write(clean)
	sum := mac.Sum(nil)
	m["chain_hash"] = hex.EncodeToString(sum)

	out, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		return err
	}
	path := filepath.Join(w.dir, r.RunID+".air.json")
	if err := writeFileAtomic(path, out, 0644); err != nil {
		return err
	}

	// Advance chain state only after a successful write, mirroring the
	// Python writer.
	w.seq++
	w.prev = sum
	if lock != nil {
		if err := lock.Truncate(0); err == nil {
			_, _ = lock.WriteAt([]byte(hex.EncodeToString(sum)), 0)
		}
	}
	return nil
}

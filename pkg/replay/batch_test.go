package replay

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestBlockedCallsAreNotReplayed(t *testing.T) {
	dir := t.TempDir()
	for name, status := range map[string]string{"a": "success", "b": "blocked"} {
		body := `{"run_id":"` + name + `","status":"` + status + `"}`
		if err := os.WriteFile(filepath.Join(dir, name+".air.json"), []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
	records, err := loadAllRecords(dir)
	if err != nil || len(records) != 1 || records[0].rec.RunID != "a" {
		t.Fatalf("%v %v", records, err)
	}
}

func TestAReportWithNothingReplayedDoesNotSayNoDrift(t *testing.T) {
	text := BatchResult{TotalTraces: 2, Errored: 2}.Text()
	if strings.Contains(text, "NO DRIFT") || !strings.Contains(text, "INCOMPLETE") {
		t.Fatal(text)
	}
}

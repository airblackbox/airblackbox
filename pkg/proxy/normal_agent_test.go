package proxy

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"

	"github.com/airblackbox/gateway/pkg/guardrails"
	"github.com/airblackbox/gateway/pkg/recorder"
)

// guarded is a gateway with guardrails.yaml exactly as users get it, and a
// function that sends one request in a session and returns the status.
func guarded(t *testing.T, endpoint, response string, change func(*Config)) (*capture, func(session, body string) *httptest.ResponseRecorder) {
	t.Helper()
	gr, err := guardrails.LoadConfig("../../guardrails.yaml")
	if err != nil {
		t.Fatal(err)
	}
	c := &capture{}
	up := mockUpstream(t, c, "application/json", response)
	cfg := Config{ProviderURL: up.URL, AnthropicURL: up.URL, Guardrails: gr, Sessions: guardrails.NewManager(time.Hour)}
	if change != nil {
		change(&cfg)
	}
	h := Handler(cfg)
	return c, func(session, body string) *httptest.ResponseRecorder {
		req := httptest.NewRequest("POST", endpoint, strings.NewReader(body))
		if session != "" {
			req.Header.Set("X-Session-ID", session)
		}
		w := httptest.NewRecorder()
		h.ServeHTTP(w, req)
		return w
	}
}

// agentSteps builds the request an agent sends at each step of a task, in
// each API shape. arg gives the argument of the tool call made at a step.
var agentSteps = map[string]struct {
	endpoint string
	request  func(steps int, arg func(int) string) string
}{
	"chat completions": {"/v1/chat/completions", func(steps int, arg func(int) string) string {
		m := `{"role":"user","content":"Summarise these files"}`
		for i := 0; i < steps; i++ {
			m += fmt.Sprintf(`,{"role":"assistant","tool_calls":[{"id":"c%d","type":"function","function":{"name":"read_file","arguments":"{\"path\":\"%s\"}"}}]},{"role":"tool","tool_call_id":"c%d","content":"text"}`, i, arg(i), i)
		}
		return `{"model":"gpt-4o","tools":[{"type":"function","function":{"name":"read_file"}}],"messages":[` + m + `]}`
	}},
	"responses": {"/v1/responses", func(steps int, arg func(int) string) string {
		m := `{"role":"user","content":"Summarise these files"}`
		for i := 0; i < steps; i++ {
			m += fmt.Sprintf(`,{"type":"function_call","call_id":"c%d","name":"read_file","arguments":"{\"path\":\"%s\"}"},{"type":"function_call_output","call_id":"c%d","output":"text"}`, i, arg(i), i)
		}
		return `{"model":"gpt-4o","tools":[{"type":"function","name":"read_file"}],"input":[` + m + `]}`
	}},
	"anthropic messages": {"/v1/messages", func(steps int, arg func(int) string) string {
		m := `{"role":"user","content":"Summarise these files"}`
		for i := 0; i < steps; i++ {
			m += fmt.Sprintf(`,{"role":"assistant","content":[{"type":"tool_use","id":"t%d","name":"read_file","input":{"path":"%s"}}]},{"role":"user","content":[{"type":"tool_result","tool_use_id":"t%d","content":"text"}]}`, i, arg(i), i)
		}
		return `{"model":"claude-sonnet-4-5","tools":[{"name":"read_file"}],"messages":[` + m + `]}`
	}},
}

const smallUsage = `{"id":"c1","usage":{"total_tokens":10}}`

// An agent offers the same tools on every request and repeats the same user
// message while it works. Neither is a loop.
func TestAnAgentMakingProgressIsNotBlocked(t *testing.T) {
	for name, api := range agentSteps {
		t.Run(name, func(t *testing.T) {
			_, send := guarded(t, api.endpoint, smallUsage, nil)
			for step := 0; step < 8; step++ {
				w := send("s", api.request(step, func(i int) string { return fmt.Sprintf("%d.txt", i) }))
				if w.Code != 200 {
					t.Fatalf("step %d: %d %s", step, w.Code, w.Body)
				}
			}
		})
	}
}

func TestAnAgentRepeatingOneCallIsBlocked(t *testing.T) {
	for name, api := range agentSteps {
		t.Run(name, func(t *testing.T) {
			_, send := guarded(t, api.endpoint, smallUsage, nil)
			var codes []int
			var last string
			for step := 0; step < 4; step++ {
				w := send("s", api.request(step, func(int) string { return "same.txt" }))
				codes, last = append(codes, w.Code), w.Body.String()
			}
			if codes[2] != 200 || codes[3] != 429 || !strings.Contains(last, "tool 'read_file' called 3 times") {
				t.Fatalf("codes %v, last %s", codes, last)
			}
		})
	}
}

const hello = `{"model":"gpt-4o","messages":[{"role":"user","content":"question %d about a different subject"}]}`

func TestASessionOverBudgetStaysBlocked(t *testing.T) {
	_, send := guarded(t, "/v1/chat/completions", `{"id":"c1","usage":{"total_tokens":90000}}`, nil)
	if w := send("big", fmt.Sprintf(hello, 0)); w.Code != 200 {
		t.Fatal(w.Code)
	}
	for i := 1; i < 4; i++ {
		if w := send("big", fmt.Sprintf(hello, i)); w.Code != 429 {
			t.Fatalf("request %d after the budget was spent: %d", i, w.Code)
		}
	}
	if w := send("other", fmt.Sprintf(hello, 9)); w.Code != 200 {
		t.Fatalf("another session was blocked too: %d", w.Code)
	}
}

func TestTheCostLimitBlocks(t *testing.T) {
	_, send := guarded(t, "/v1/chat/completions", `{"id":"c1","usage":{"total_tokens":2000000}}`, func(c *Config) {
		c.Guardrails.Budgets.MaxSessionTokens = 100_000_000
		c.Guardrails.Budgets.MaxSessionCostUSD = 4 // 2M tokens of gpt-4o at $2.50 per million is $5
	})
	send("s", fmt.Sprintf(hello, 0))
	if w := send("s", fmt.Sprintf(hello, 1)); w.Code != 429 || !strings.Contains(w.Body.String(), "cost_budget") {
		t.Fatalf("%d %s", w.Code, w.Body)
	}
}

func TestAnErrorSpiralLetsTheAgentTryAgainLater(t *testing.T) {
	failing := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(500) }))
	defer failing.Close()
	_, send := guarded(t, "/v1/chat/completions", "", func(c *Config) { c.ProviderURL = failing.URL })
	var codes []int
	for i := 0; i < 5; i++ {
		codes = append(codes, send("s", fmt.Sprintf(hello, i)).Code)
	}
	if fmt.Sprint(codes) != "[500 500 500 429 500]" {
		t.Fatalf("codes %v", codes)
	}
}

// Without X-Session-ID, everyone using an API key looks like one session.
func TestTrafficWithoutASessionIDIsNotBlocked(t *testing.T) {
	_, send := guarded(t, "/v1/chat/completions", `{"id":"c1","usage":{"total_tokens":90000}}`, nil)
	for i := 0; i < 8; i++ {
		if w := send("", `{"model":"gpt-4o","messages":[{"role":"user","content":"classify this ticket"}]}`); w.Code != 200 {
			t.Fatalf("request %d: %d", i, w.Code)
		}
	}
}

func TestPersonalDataIsRedactedFromTheWholeConversation(t *testing.T) {
	const ssn, card = "123-45-6789", "4111 1111 1111 1111"
	for name, tc := range map[string]struct{ endpoint, body string }{
		"earlier turn":      {"/v1/chat/completions", `{"messages":[{"role":"user","content":"my ssn is ` + ssn + `"},{"role":"assistant","content":"noted"},{"role":"user","content":"thanks"}]}`},
		"second text part":  {"/v1/chat/completions", `{"messages":[{"role":"user","content":[{"type":"text","text":"hi"},{"type":"text","text":"` + card + `"}]}]}`},
		"tool result":       {"/v1/chat/completions", `{"messages":[{"role":"user","content":"look me up"},{"role":"tool","tool_call_id":"1","content":"ssn ` + ssn + `"}]}`},
		"responses text":    {"/v1/responses", `{"input":"card ` + card + `"}`},
		"responses items":   {"/v1/responses", `{"input":[{"role":"user","content":[{"type":"input_text","text":"` + ssn + `"}]},{"type":"function_call_output","output":"` + ssn + `"}]}`},
		"anthropic system":  {"/v1/messages", `{"system":[{"type":"text","text":"` + ssn + `"}],"messages":[{"role":"user","content":"hi"}]}`},
		"anthropic tool":    {"/v1/messages", `{"messages":[{"role":"assistant","content":[{"type":"tool_use","id":"1","name":"f","input":{"who":"` + ssn + `"}}]},{"role":"user","content":[{"type":"tool_result","tool_use_id":"1","content":[{"type":"text","text":"` + card + `"}]}]}]}`},
		"function argument": {"/v1/chat/completions", `{"messages":[{"role":"assistant","tool_calls":[{"id":"1","function":{"name":"f","arguments":"{\"ssn\":\"` + ssn + `\"}"}}]}]}`},
	} {
		t.Run(name, func(t *testing.T) {
			c, send := guarded(t, tc.endpoint, smallUsage, nil)
			if w := send("s", tc.body); w.Code != 200 {
				t.Fatal(w.Code)
			}
			_, _, sent, _ := c.snapshot()
			if strings.Contains(string(sent), ssn) || strings.Contains(string(sent), card) || !json.Valid(sent) {
				t.Fatalf("the provider received %s", sent)
			}
		})
	}
}

func TestRequestsWithoutPersonalDataAreSentUnchanged(t *testing.T) {
	body := `{ "model":"gpt-4o", "seed":12345678901234567890, "messages":[{"role":"user","content":"<b> order 1234567890123, at 1766620800000"},{"role":"assistant","content":[{"type":"thinking","thinking":"123-45-6789","signature":"x"}]}]}`
	c, send := guarded(t, "/v1/messages", smallUsage, nil)
	send("s", body)
	if _, _, sent, _ := c.snapshot(); string(sent) != body {
		t.Fatalf("sent %s", sent)
	}
}

// A refusal is part of the audit trail, and its record is complete once
// Drain returns, as at shutdown.
func TestBlockedRequestsAreRecorded(t *testing.T) {
	dir := t.TempDir()
	rec, err := recorder.NewWriter(dir)
	if err != nil {
		t.Fatal(err)
	}
	_, send := guarded(t, "/v1/chat/completions", smallUsage, func(c *Config) {
		c.Recorder = rec
		c.Guardrails.Prevention.PII.RedactMode = "block"
	})
	w := send("s", `{"model":"gpt-4o","messages":[{"role":"user","content":"ssn 123-45-6789"}]}`)
	if w.Code != 403 {
		t.Fatal(w.Code)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 5*time.Second)
	defer cancel()
	if err := Drain(ctx); err != nil {
		t.Fatal(err)
	}
	r, err := recorder.Load(dir + "/" + w.Header().Get("x-run-id") + ".air.json")
	if err != nil || r.Status != "blocked" || !strings.HasPrefix(r.Error, "prevention: ") {
		t.Fatalf("%+v %v", r, err)
	}
}

// Package proxy implements an OpenAI-compatible reverse proxy that intercepts
// LLM calls, vaults content, emits OTel spans, and writes AIR records.
package proxy

import (
	"bytes"
	"context"
	"crypto/sha256"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/airblackbox/gateway/pkg/guardrails"
	"github.com/airblackbox/gateway/pkg/recorder"
	"github.com/airblackbox/gateway/pkg/trust"
	"github.com/airblackbox/gateway/pkg/vault"
	"github.com/google/uuid"
	"go.opentelemetry.io/otel"
	"go.opentelemetry.io/otel/attribute"
	"go.opentelemetry.io/otel/trace"
)

var tracer = otel.Tracer("air-blackbox-gateway")

// upstreamClient has no overall timeout: a streamed answer can run for many
// minutes, and an overall limit cut such streams off while the client saw a
// normal end. The caller's own timeout ends a call (the upstream request
// carries the client's context); the transport bounds the steps that should
// be quick, and how long an answer may take to start arriving.
var upstreamClient = &http.Client{
	Transport: &http.Transport{
		Proxy:                 http.ProxyFromEnvironment,
		DialContext:           (&net.Dialer{Timeout: 30 * time.Second, KeepAlive: 30 * time.Second}).DialContext,
		ForceAttemptHTTP2:     true,
		TLSHandshakeTimeout:   15 * time.Second,
		ResponseHeaderTimeout: 10 * time.Minute, // the provider SDKs' own default request timeout
		ExpectContinueTimeout: time.Second,
		// Go's default keeps 2 idle connections per host, so concurrent
		// calls opened a new connection (and TLS handshake) almost every time.
		MaxIdleConns:        512,
		MaxIdleConnsPerHost: 256,
		IdleConnTimeout:     90 * time.Second,
	},
}

// streamWriteTimeout bounds each write to the client. The server has no
// overall write timeout (it would cut long streams); this stops a client that
// stopped reading from holding the call open indefinitely.
const streamWriteTimeout = 2 * time.Minute

// hopHeaders are connection-level headers a proxy must not forward (RFC 9110 §7.6.1).
var hopHeaders = []string{"Connection", "Keep-Alive", "Proxy-Authenticate", "Proxy-Authorization",
	"Proxy-Connection", "Te", "Trailer", "Transfer-Encoding", "Upgrade"}

func removeHopHeaders(h http.Header) {
	for _, v := range h.Values("Connection") {
		for _, name := range strings.Split(v, ",") {
			if name = strings.TrimSpace(name); name != "" {
				h.Del(name)
			}
		}
	}
	for _, name := range hopHeaders {
		h.Del(name)
	}
}

// upstreamHeaders is the client's request headers as the provider should
// see them: everything the SDK sent (organization and project headers, beta
// flags, its User-Agent) except connection headers and the gateway's own.
func upstreamHeaders(r *http.Request, cfg Config, endpoint string) http.Header {
	h := r.Header.Clone()
	removeHopHeaders(h)
	for _, name := range []string{"X-Gateway-Key", "X-Air-Config-Hash", "X-Session-Id", "Host",
		// The body may have been rewritten, and leaving compression to the
		// transport is what makes it decompress the response we parse.
		"Content-Length", "Accept-Encoding"} {
		h.Del(name)
	}
	// On the OpenAI-shaped endpoints X-Api-Key is accepted as the gateway key
	// when X-Gateway-Key is absent; that secret must not reach the provider.
	if endpoint != "/v1/messages" && cfg.GatewayKey != "" && r.Header.Get("X-Gateway-Key") == "" {
		h.Del("X-Api-Key")
	}
	h.Set("Content-Type", "application/json")
	return h
}

// copyResponseHeaders passes the provider's response headers to the client,
// so SDK retries see retry-after, x-should-retry and the rate-limit headers.
func copyResponseHeaders(dst, src http.Header) {
	for name, values := range src {
		dst[name] = append([]string(nil), values...)
	}
	removeHopHeaders(dst)
	dst.Del("Content-Length") // the response is re-framed here
}

// extendWriteDeadline gives the next write to the client streamWriteTimeout.
// Writers without deadline support (tests) are left as they are.
func extendWriteDeadline(w http.ResponseWriter) {
	_ = http.NewResponseController(w).SetWriteDeadline(time.Now().Add(streamWriteTimeout))
}

// writeGatewayError writes an error the gateway itself raises, as JSON in the
// providers' {"error": {"type", "message"}} shape so SDKs surface it.
func writeGatewayError(w http.ResponseWriter, status int, errType, message string) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	json.NewEncoder(w).Encode(map[string]interface{}{
		"error": map[string]interface{}{"type": errType, "message": message},
	})
}

// upstreamErrorText describes a provider error for the record: the HTTP
// status and the provider's error type, never its message, which can quote
// the request.
func upstreamErrorText(status int, body []byte) string {
	var parsed struct {
		Error *struct {
			Type string `json:"type"`
			Code string `json:"code"`
		} `json:"error"`
	}
	text := fmt.Sprintf("upstream HTTP %d", status)
	if json.Unmarshal(body, &parsed) == nil && parsed.Error != nil {
		if t := firstNonEmpty(parsed.Error.Type, parsed.Error.Code); t != "" {
			text += " " + t
		}
	}
	return text
}

func firstNonEmpty(values ...string) string {
	for _, v := range values {
		if v != "" {
			return v
		}
	}
	return ""
}

// DefaultAnthropicURL is where /v1/messages is forwarded when AnthropicURL is unset.
const DefaultAnthropicURL = "https://api.anthropic.com"

// Config holds proxy configuration.
type Config struct {
	ProviderURL  string                         // e.g. https://api.openai.com (chat completions, responses)
	AnthropicURL string                         // upstream for /v1/messages ("" = DefaultAnthropicURL)
	Vault        *vault.Client                  // S3 vault for content (nil = disabled)
	Recorder     *recorder.Writer               // AIR file writer (nil = disabled)
	GatewayKey   string                         // optional API key required to use the gateway
	Guardrails   *guardrails.Config             // guardrails configuration (nil = disabled)
	Sessions     *guardrails.Manager            // session state for guardrails (nil = disabled)
	Analytics    *guardrails.PerformanceTracker // optimization analytics (nil = disabled)
	AuditChain   *trust.AuditChain              // cryptographic audit chain (nil = disabled)
	ConfigHash   string                         // agent config bundle hash stamped into records ("" = unset)
	OTelEnabled  bool                           // traces are exported (reported by /v1/records)
}

// Handler returns an http.Handler that proxies OpenAI-compatible requests.
func Handler(cfg Config) http.Handler {
	mux := http.NewServeMux()

	mux.HandleFunc("/v1/chat/completions", func(w http.ResponseWriter, r *http.Request) {
		if !authenticateGateway(w, r, cfg.GatewayKey) {
			return
		}
		handleProxy(w, r, cfg, "/v1/chat/completions")
	})

	mux.HandleFunc("/v1/responses", func(w http.ResponseWriter, r *http.Request) {
		if !authenticateGateway(w, r, cfg.GatewayKey) {
			return
		}
		handleProxy(w, r, cfg, "/v1/responses")
	})

	// Anthropic Messages API. The Anthropic SDK sends its API key as
	// x-api-key, so the gateway key may only come from X-Gateway-Key here:
	// accepting x-api-key would compare (and, if it matched, forward) the
	// wrong secret.
	mux.HandleFunc("/v1/messages", func(w http.ResponseWriter, r *http.Request) {
		if !authenticateGatewayHeader(w, r, cfg.GatewayKey, false) {
			return
		}
		handleProxy(w, r, cfg, "/v1/messages")
	})

	mux.HandleFunc("/v1/analytics", func(w http.ResponseWriter, r *http.Request) {
		if !authenticateGateway(w, r, cfg.GatewayKey) {
			return
		}
		handleAnalytics(w, r, cfg)
	})

	mux.HandleFunc("/v1/audit", func(w http.ResponseWriter, r *http.Request) {
		if !authenticateGateway(w, r, cfg.GatewayKey) {
			return
		}
		handleAudit(w, r, cfg)
	})

	mux.HandleFunc("/v1/audit/export", func(w http.ResponseWriter, r *http.Request) {
		if !authenticateGateway(w, r, cfg.GatewayKey) {
			return
		}
		handleAuditExport(w, r, cfg)
	})

	mux.HandleFunc("/v1/records", func(w http.ResponseWriter, r *http.Request) {
		if !authenticateGateway(w, r, cfg.GatewayKey) {
			return
		}
		handleRecords(w, r, cfg)
	})

	mux.HandleFunc("/health", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json")
		w.Write([]byte(`{"status":"ok"}`))
	})

	return mux
}

// authenticateGateway checks the x-gateway-key header if a key is configured.
// Returns true if auth passes (or no key is configured), false if rejected.
func authenticateGateway(w http.ResponseWriter, r *http.Request, gatewayKey string) bool {
	return authenticateGatewayHeader(w, r, gatewayKey, true)
}

// authenticateGatewayHeader is authenticateGateway with control over the
// X-Api-Key fallback, which must be off for APIs that use x-api-key as the
// provider credential (Anthropic).
func authenticateGatewayHeader(w http.ResponseWriter, r *http.Request, gatewayKey string, allowAPIKeyHeader bool) bool {
	if gatewayKey == "" {
		return true // no gateway auth configured
	}
	provided := r.Header.Get("X-Gateway-Key")
	if provided == "" && allowAPIKeyHeader {
		provided = r.Header.Get("X-Api-Key")
	}
	if subtle.ConstantTimeCompare([]byte(provided), []byte(gatewayKey)) != 1 {
		http.Error(w, `{"error":"unauthorized: invalid or missing gateway key"}`, http.StatusUnauthorized)
		return false
	}
	return true
}

// chatRequest is the minimal OpenAI chat completion request we need to parse.
// Input carries the Responses API equivalent of Messages.
type chatRequest struct {
	Model    string          `json:"model"`
	Messages json.RawMessage `json:"messages"`
	Input    json.RawMessage `json:"input"`
	Stream   bool            `json:"stream,omitempty"`
}

// promptText returns the last user prompt regardless of API shape: chat
// completions carry it in messages, the Responses API in input.
func (r chatRequest) promptText() string {
	if text := extractPromptText(r.Messages); text != "" {
		return text
	}
	return extractResponsesInput(r.Input)
}

// chatResponse is the minimal response structure for token extraction.
type chatResponse struct {
	ID    string     `json:"id"`
	Model string     `json:"model"`
	Usage *usageJSON `json:"usage"`
}

// usageJSON reads token usage in any of the three API shapes: chat
// completions (prompt_tokens / completion_tokens / total_tokens), the
// Responses API (input_tokens / output_tokens / total_tokens) and the
// Anthropic Messages API (input_tokens / output_tokens, no total; cache
// reads and writes are counted separately and are part of the input).
type usageJSON struct {
	PromptTokens             int `json:"prompt_tokens"`
	CompletionTokens         int `json:"completion_tokens"`
	TotalTokens              int `json:"total_tokens"`
	InputTokens              int `json:"input_tokens"`
	OutputTokens             int `json:"output_tokens"`
	CacheCreationInputTokens int `json:"cache_creation_input_tokens"`
	CacheReadInputTokens     int `json:"cache_read_input_tokens"`
}

func (u *usageJSON) tokens() recorder.Tokens {
	if u == nil {
		return recorder.Tokens{}
	}
	prompt := u.PromptTokens
	if prompt == 0 {
		prompt = u.InputTokens + u.CacheCreationInputTokens + u.CacheReadInputTokens
	}
	completion := u.CompletionTokens
	if completion == 0 {
		completion = u.OutputTokens
	}
	total := u.TotalTokens
	if total == 0 {
		total = prompt + completion
	}
	return recorder.Tokens{Prompt: prompt, Completion: completion, Total: total}
}

func handleProxy(w http.ResponseWriter, r *http.Request, cfg Config, endpoint string) {
	start := time.Now()

	// Per-request config attestation overrides the gateway-wide hash.
	// cfg is a value copy, so this mutation is request-local.
	if h := r.Header.Get("X-Air-Config-Hash"); h != "" {
		cfg.ConfigHash = h
	}

	// Generate run ID.
	runID := uuid.New().String()

	ctx, span := tracer.Start(r.Context(), "llm.call",
		trace.WithAttributes(
			attribute.String("gen_ai.run.id", runID),
			attribute.String("gen_ai.request.endpoint", endpoint),
		),
	)
	defer span.End()

	// Read request body.
	reqBody, err := io.ReadAll(r.Body)
	if err != nil {
		http.Error(w, `{"error":"failed to read request"}`, http.StatusBadRequest)
		return
	}
	r.Body.Close()

	// Parse model name and check for streaming.
	var req chatRequest
	if err := json.Unmarshal(reqBody, &req); err == nil {
		span.SetAttributes(
			attribute.String("gen_ai.request.model", req.Model),
			attribute.String("gen_ai.operation.name", "chat"),
		)
		if req.Model != "" {
			span.SetName("chat " + req.Model)
		}
	}

	// Determine provider from model name.
	provider := inferProvider(req.Model, upstreamBase(cfg, endpoint))
	if provider == "unknown" && endpoint == "/v1/messages" {
		provider = "anthropic" // an alias ("sonnet") or a cloud model id, through an internal proxy
	}
	span.SetAttributes(
		attribute.String("gen_ai.system", provider),
		attribute.String("gen_ai.provider.name", provider),
	)

	// --- Prevention layer (opt-in) ---
	// Runs BEFORE detection. May modify the request body (PII redaction, tool filtering,
	// model downgrade) or block entirely. Returns 403 for policy blocks.
	if cfg.Guardrails != nil {
		sessionID := extractSessionID(r)
		toolNames := extractToolNames(reqBody)
		sessionTokens := 0
		if cfg.Sessions != nil {
			sessionTokens = cfg.Sessions.GetSessionTokens(sessionID)
		}

		prevResult := guardrails.EvaluatePrevention(cfg.Guardrails, reqBody, toolNames, req.Model, sessionTokens)
		if prevResult.Blocked {
			log.Printf("[prevention] blocked: %s (session=%s)", prevResult.BlockReason, sessionID)
			w.Header().Set("Content-Type", "application/json")
			w.Header().Set("x-run-id", runID)
			w.WriteHeader(http.StatusForbidden)
			json.NewEncoder(w).Encode(map[string]interface{}{
				"error": map[string]interface{}{
					"type":    "prevention_policy_blocked",
					"message": prevResult.BlockReason,
				},
			})
			go guardrails.SendWebhookAlert(cfg.Guardrails.Alerts.WebhookURL, &guardrails.Violation{
				Rule:      "prevention",
				Message:   prevResult.BlockReason,
				SessionID: sessionID,
			})
			recordBlocked(cfg, runID, span, req.Model, provider, endpoint, start, "prevention: "+prevResult.BlockReason)
			return
		}
		if prevResult.ModifiedBody != nil {
			reqBody = prevResult.ModifiedBody
			// Re-parse the modified body so downstream uses the updated model/messages.
			json.Unmarshal(reqBody, &req)
			log.Printf("[prevention] request modified: pii_redacted=%v tools_filtered=%v model_downgraded=%s",
				prevResult.PIIRedacted, prevResult.ToolsFiltered, prevResult.ModelDowngraded)
		}
	}

	// --- Optimization: model routing (opt-in) ---
	// Checks analytics data and auto-routes to a better model if the current one is struggling.
	if cfg.Guardrails != nil && cfg.Analytics != nil {
		decision := guardrails.EvaluateRouting(cfg.Guardrails.Optimization, cfg.Analytics, req.Model)
		if decision.RoutedModel != decision.OriginalModel {
			log.Printf("[optimization] model routed: %s → %s (%s: %s)",
				decision.OriginalModel, decision.RoutedModel, decision.Rule, decision.Reason)
			req.Model = decision.RoutedModel
			// Rewrite the model in the request body so upstream gets the routed model.
			var raw map[string]interface{}
			if err := json.Unmarshal(reqBody, &raw); err == nil {
				raw["model"] = decision.RoutedModel
				if rewritten, err := json.Marshal(raw); err == nil {
					reqBody = rewritten
				}
			}
			w.Header().Set("X-Model-Routed", decision.RoutedModel)
		}
	}

	// --- Detection layer (opt-in) ---
	// Catches runaway agents: token budgets, prompt loops, tool retry storms, error spirals.
	// Returns 429 for guardrail violations. Approval webhook can override blocks.
	//
	// Only a session the caller names (X-Session-ID) is blocked. Without one,
	// everything using an API key looks like a single session, where high
	// token use and similar prompts are ordinary, so a violation is logged and
	// alerted but the request goes through.
	if cfg.Guardrails != nil && cfg.Sessions != nil {
		sessionID := extractSessionID(r)
		cfg.Sessions.GetOrCreate(sessionID)

		promptText := req.newUserText()
		toolCalls := req.newToolCalls()
		cfg.Sessions.RecordRequest(sessionID, promptText, toolCalls)

		evalReq := &guardrails.EvalRequest{
			PromptText: promptText,
			ToolNames:  toolCalls,
			Model:      req.Model,
		}
		if v := guardrails.Evaluate(cfg.Guardrails, cfg.Sessions, sessionID, evalReq); v != nil {
			named := r.Header.Get("X-Session-ID") != ""
			approved := false
			if named {
				// Check approval webhook before blocking.
				approved, _ = guardrails.RequestApproval(r.Context(), cfg.Guardrails.Prevention.Approval, v)
			}
			if !named {
				log.Printf("[guardrails] %s: %s Not blocked: the request has no X-Session-ID.", v.Rule, v.Message)
				go guardrails.SendWebhookAlert(cfg.Guardrails.Alerts.WebhookURL, v)
				cfg.Sessions.Remove(sessionID) // alert once per occurrence, not on every request
			} else if approved {
				log.Printf("[guardrails] %s: approved via webhook (session=%s)", v.Rule, sessionID)
			} else {
				log.Printf("[guardrails] %s: %s (session=%s)", v.Rule, v.Message, sessionID)
				w.Header().Set("Content-Type", "application/json")
				w.Header().Set("x-run-id", runID)
				w.WriteHeader(http.StatusTooManyRequests)
				json.NewEncoder(w).Encode(map[string]interface{}{
					"error": map[string]interface{}{
						"type":       "agent_guardrail_triggered",
						"rule":       v.Rule,
						"message":    v.Message,
						"session_id": v.SessionID,
						"details":    v.Details,
					},
				})
				go guardrails.SendWebhookAlert(cfg.Guardrails.Alerts.WebhookURL, v)
				recordBlocked(cfg, runID, span, req.Model, provider, endpoint, start, "guardrail: "+v.Rule)
				if v.Rule == "error_spiral" {
					// Blocked requests bring no success that could end the
					// spiral, so start over and let the next one try.
					// The other limits stay: a session over its budget must
					// not get a new one by asking again.
					cfg.Sessions.Remove(sessionID)
				}
				return
			}
		}
	}

	// Forward to upstream provider, with the client's query string (Azure's
	// api-version, the Anthropic SDK's beta flag) and headers.
	upstream := upstreamBase(cfg, endpoint) + endpoint
	if r.URL.RawQuery != "" {
		upstream += "?" + r.URL.RawQuery
	}
	proxyReq, err := http.NewRequestWithContext(ctx, "POST", upstream, bytes.NewReader(reqBody))
	if err != nil {
		writeGatewayError(w, http.StatusInternalServerError, "gateway_error", "failed to create upstream request")
		return
	}
	proxyReq.Header = upstreamHeaders(r, cfg, endpoint)

	resp, err := upstreamClient.Do(proxyReq)
	if err != nil {
		span.SetAttributes(attribute.String("error", err.Error()))
		writeGatewayError(w, http.StatusBadGateway, "upstream_unreachable", "upstream: "+err.Error())

		// --- Optimization: record upstream failure ---
		if cfg.Analytics != nil {
			errorType := guardrails.ClassifyFailure(502, err.Error())
			duration := time.Since(start)
			cfg.Analytics.RecordCall(req.Model, duration.Milliseconds(), 0, 0, 0, "error", errorType)
		}

		if cfg.Guardrails != nil && cfg.Sessions != nil {
			cfg.Sessions.RecordResponse(extractSessionID(r), 0, true) // counts toward an error spiral
		}

		// Fire-and-forget: vault + AIR record for failed requests.
		startRecord(cfg, runID, span, req.Model, provider, endpoint,
			reqBody, nil, start, "error", err.Error())
		return
	}
	defer resp.Body.Close()

	copyResponseHeaders(w.Header(), resp.Header)
	// Set run_id header early so the client gets it even for streaming responses.
	w.Header().Set("x-run-id", runID)

	// --- Streaming vs non-streaming response handling ---
	var tokens recorder.Tokens
	broken := false
	if req.Stream && strings.HasPrefix(resp.Header.Get("Content-Type"), "text/event-stream") {
		tokens, broken = handleStreamingResponse(w, resp, cfg, runID, span, req, provider, endpoint, reqBody, start)
	} else {
		tokens = handleBufferedResponse(w, resp, cfg, runID, span, req, provider, endpoint, reqBody, start)
	}

	// Update guardrails session state after response.
	if cfg.Guardrails != nil && cfg.Sessions != nil {
		sessionID := extractSessionID(r)
		isError := resp.StatusCode >= 400 || broken
		cfg.Sessions.RecordResponse(sessionID, tokens.Total, isError)
	}

	// The upstream stream broke while the client was still reading. Ending
	// the response normally would hand the client a truncated answer as if
	// it were complete; aborting the connection makes its SDK raise.
	if broken {
		panic(http.ErrAbortHandler)
	}
}

// handleStreamingResponse forwards SSE chunks to the client in real-time while
// capturing the full response in the background for vault storage.
// It returns the token usage extracted from the stream (zero if unavailable)
// and whether the upstream stream broke while the client was still reading.
func handleStreamingResponse(w http.ResponseWriter, resp *http.Response,
	cfg Config, runID string, span trace.Span, req chatRequest,
	provider, endpoint string, reqBody []byte, start time.Time) (recorder.Tokens, bool) {

	// Set streaming headers.
	w.Header().Set("Content-Type", "text/event-stream")
	w.Header().Set("Cache-Control", "no-cache")
	w.Header().Set("Connection", "keep-alive")
	w.WriteHeader(resp.StatusCode)

	flusher, canFlush := w.(http.Flusher)

	// Buffer the full response for vault/recording while streaming to client.
	var fullResponse bytes.Buffer
	buf := make([]byte, 4096)

	var readErr error
	for {
		n, err := resp.Body.Read(buf)
		if n > 0 {
			fullResponse.Write(buf[:n])
			extendWriteDeadline(w)
			w.Write(buf[:n])
			if canFlush {
				flusher.Flush()
			}
		}
		if err != nil {
			if err != io.EOF {
				readErr = err
				log.Printf("[%s] stream read error: %v", runID, err)
			}
			break
		}
	}

	duration := time.Since(start)
	span.SetAttributes(attribute.Int64("gen_ai.duration_ms", duration.Milliseconds()))
	span.SetAttributes(attribute.Bool("gen_ai.stream", true))

	// Parse token usage from the final SSE chunk if available.
	// OpenAI includes usage in the last data chunk when stream_options.include_usage=true.
	respBytes := fullResponse.Bytes()
	tokens := extractStreamTokens(respBytes)
	if tokens.Total > 0 {
		span.SetAttributes(
			attribute.Int("gen_ai.usage.prompt_tokens", tokens.Prompt),
			attribute.Int("gen_ai.usage.completion_tokens", tokens.Completion),
			attribute.Int("gen_ai.usage.input_tokens", tokens.Prompt),
			attribute.Int("gen_ai.usage.output_tokens", tokens.Completion),
		)
	}

	status, errMsg := "success", ""
	broken := false
	switch {
	case resp.StatusCode >= 400:
		status, errMsg = "error", upstreamErrorText(resp.StatusCode, respBytes)
	case readErr != nil && errors.Is(readErr, context.Canceled):
		// The client went away; the request context, and so the upstream
		// read, was cancelled with it.
		status, errMsg = "error", "client disconnected before the stream ended"
	case readErr != nil:
		status, errMsg = "error", "upstream stream broke: "+readErr.Error()
		broken = true
	default:
		if e := streamErrorEvent(respBytes); e != "" {
			status, errMsg = "error", "provider error in stream: "+e
		}
	}

	log.Printf("[%s] %s model=%s tokens=%d duration=%dms status=%s stream=true",
		runID, endpoint, req.Model, tokens.Total, duration.Milliseconds(), status)

	// --- Optimization: record metrics + classify failures ---
	if cfg.Analytics != nil {
		errorType := ""
		if resp.StatusCode >= 400 {
			errorType = guardrails.ClassifyFailure(resp.StatusCode, string(respBytes))
		}
		cfg.Analytics.RecordCall(req.Model, duration.Milliseconds(),
			tokens.Prompt, tokens.Completion, tokens.Total, status, errorType)
	}

	// Fire-and-forget: vault + AIR record in background.
	startRecord(cfg, runID, span, req.Model, provider, endpoint,
		reqBody, respBytes, start, status, errMsg)
	return tokens, broken
}

// streamErrorEvent finds an error the provider reported inside a stream that
// began with HTTP 200: Anthropic's "error" event, the Responses API's
// "error" and "response.failed" events, or a chat completions chunk carrying
// "error". It returns the error's type (never its message, which can quote
// the request), or "" when the stream reported none.
func streamErrorEvent(data []byte) string {
	for _, raw := range strings.Split(string(data), "\n") {
		line := strings.TrimSpace(raw)
		if !strings.HasPrefix(line, "data:") {
			continue
		}
		payload := strings.TrimSpace(strings.TrimPrefix(line, "data:"))
		if !strings.Contains(payload, `"error"`) && !strings.Contains(payload, "response.failed") {
			continue // the common case, without a parse
		}
		var ev struct {
			Type     string          `json:"type"`
			Code     string          `json:"code"`
			Error    json.RawMessage `json:"error"`
			Response *struct {
				Error json.RawMessage `json:"error"`
			} `json:"response"`
		}
		if json.Unmarshal([]byte(payload), &ev) != nil {
			continue
		}
		switch {
		case ev.Type == "error":
			return firstNonEmpty(errorType(ev.Error), ev.Code, "error")
		case ev.Type == "response.failed":
			if ev.Response != nil {
				return firstNonEmpty(errorType(ev.Response.Error), "response.failed")
			}
			return "response.failed"
		case ev.Type == "" && len(ev.Error) > 0 && string(ev.Error) != "null":
			return firstNonEmpty(errorType(ev.Error), "error")
		}
	}
	return ""
}

// errorType reads "type" (or "code") from a provider error object.
func errorType(raw json.RawMessage) string {
	var e struct {
		Type string `json:"type"`
		Code string `json:"code"`
	}
	if json.Unmarshal(raw, &e) != nil {
		return ""
	}
	return firstNonEmpty(e.Type, e.Code)
}

// handleBufferedResponse handles traditional (non-streaming) responses.
// It returns the token usage extracted from the response (zero if unavailable).
func handleBufferedResponse(w http.ResponseWriter, resp *http.Response,
	cfg Config, runID string, span trace.Span, req chatRequest,
	provider, endpoint string, reqBody []byte, start time.Time) recorder.Tokens {

	// Read response body.
	respBody, err := io.ReadAll(resp.Body)
	if err != nil {
		writeGatewayError(w, http.StatusBadGateway, "upstream_read_failed", "failed to read upstream response: "+err.Error())
		startRecord(cfg, runID, span, req.Model, provider, endpoint,
			reqBody, nil, start, "error", "upstream response broke: "+err.Error())
		return recorder.Tokens{}
	}

	// Extract token usage.
	var tokens recorder.Tokens
	var respParsed chatResponse
	if err := json.Unmarshal(respBody, &respParsed); err == nil && respParsed.Usage != nil {
		tokens = respParsed.Usage.tokens()
		span.SetAttributes(
			attribute.Int("gen_ai.usage.prompt_tokens", tokens.Prompt),
			attribute.Int("gen_ai.usage.completion_tokens", tokens.Completion),
			attribute.Int("gen_ai.usage.input_tokens", tokens.Prompt),
			attribute.Int("gen_ai.usage.output_tokens", tokens.Completion),
			attribute.String("gen_ai.response.model", respParsed.Model),
		)
	}

	duration := time.Since(start)
	span.SetAttributes(attribute.Int64("gen_ai.duration_ms", duration.Milliseconds()))

	status, errMsg := "success", ""
	if resp.StatusCode >= 400 {
		status, errMsg = "error", upstreamErrorText(resp.StatusCode, respBody)
	}

	// --- Optimization: classify failures (before the headers are sent) ---
	errorType := ""
	if cfg.Analytics != nil && resp.StatusCode >= 400 {
		errorType = guardrails.ClassifyFailure(resp.StatusCode, string(respBody))
		w.Header().Set("X-Error-Class", errorType)
	}

	// Return response to caller, in the content type the provider sent.
	if w.Header().Get("Content-Type") == "" {
		w.Header().Set("Content-Type", "application/json")
	}
	w.WriteHeader(resp.StatusCode)
	extendWriteDeadline(w)
	w.Write(respBody)

	log.Printf("[%s] %s model=%s tokens=%d duration=%dms status=%s",
		runID, endpoint, req.Model, tokens.Total, duration.Milliseconds(), status)

	// --- Optimization: record metrics ---
	if cfg.Analytics != nil {
		cfg.Analytics.RecordCall(req.Model, duration.Milliseconds(),
			tokens.Prompt, tokens.Completion, tokens.Total, status, errorType)
	}

	// Fire-and-forget: vault + AIR record in background.
	startRecord(cfg, runID, span, req.Model, provider, endpoint,
		reqBody, respBody, start, status, errMsg)
	return tokens
}

// background counts records still being written. See Drain.
var background sync.WaitGroup

// Drain waits for records still being written, so a shutdown does not lose
// the last calls. It gives up when ctx ends.
func Drain(ctx context.Context) error {
	done := make(chan struct{})
	go func() { background.Wait(); close(done) }()
	select {
	case <-done:
		return nil
	case <-ctx.Done():
		return ctx.Err()
	}
}

// startRecord runs backgroundRecord off the request path.
func startRecord(cfg Config, runID string, span trace.Span, model, provider, endpoint string,
	reqBody, respBody []byte, start time.Time, status, errMsg string) {
	background.Add(1)
	go func() {
		defer background.Done()
		backgroundRecord(cfg, runID, span, model, provider, endpoint, reqBody, respBody, start, status, errMsg)
	}()
}

// recordBlocked records a request the gateway refused. Its body is left out:
// a refused request can hold the very data the policy keeps from leaving.
func recordBlocked(cfg Config, runID string, span trace.Span, model, provider, endpoint string,
	start time.Time, reason string) {
	startRecord(cfg, runID, span, model, provider, endpoint, nil, nil, start, "blocked", reason)
}

// backgroundRecord handles vault storage and AIR record writing off the hot path.
// Failures are logged but never block the response to the caller.
func backgroundRecord(cfg Config, runID string, span trace.Span,
	model, provider, endpoint string,
	reqBody, respBody []byte, start time.Time, status, errMsg string) {

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()

	// Vault the request (best-effort).
	reqRef, err := vaultStore(ctx, cfg.Vault, runID, "request.json", reqBody)
	if err != nil {
		log.Printf("[%s] vault request (background): %v", runID, err)
	}

	// Vault the response (best-effort).
	var respRef vault.Ref
	if respBody != nil {
		respRef, err = vaultStore(ctx, cfg.Vault, runID, "response.json", respBody)
		if err != nil {
			log.Printf("[%s] vault response (background): %v", runID, err)
		}
	}

	// Extract tokens from response if we have it.
	var tokens recorder.Tokens
	if respBody != nil {
		var respParsed chatResponse
		if err := json.Unmarshal(respBody, &respParsed); err == nil && respParsed.Usage != nil {
			tokens = respParsed.Usage.tokens()
		} else {
			// Try extracting from SSE stream.
			tokens = extractStreamTokens(respBody)
		}
	}

	// Write AIR record (best-effort).
	writeAIRRecord(cfg.Recorder, runID, span, model, provider, endpoint,
		reqRef, respRef, tokens, start, status, errMsg, cfg.ConfigHash)

	// Append to cryptographic audit chain (best-effort).
	if cfg.AuditChain != nil {
		recordJSON, _ := json.Marshal(map[string]interface{}{
			"run_id":    runID,
			"model":     model,
			"provider":  provider,
			"endpoint":  endpoint,
			"status":    status,
			"tokens":    tokens,
			"timestamp": start.UTC(),
		})
		cfg.AuditChain.Append(runID, recordJSON)
	}
}

// extractStreamTokens extracts token usage from an SSE stream in any of the
// three API shapes:
//   - chat completions: usage on the last data chunk (when the request set
//     stream_options.include_usage=true)
//   - Responses API: response.usage on the response.completed event
//   - Anthropic Messages: input tokens on message_start's message.usage,
//     the final output count on the last message_delta's usage
func extractStreamTokens(data []byte) recorder.Tokens {
	var anthropicIn *usageJSON
	var anthropicOut *usageJSON
	var last recorder.Tokens
	found := false
	for _, raw := range strings.Split(string(data), "\n") {
		line := strings.TrimSpace(raw)
		if !strings.HasPrefix(line, "data:") {
			continue
		}
		payload := strings.TrimSpace(strings.TrimPrefix(line, "data:"))
		if payload == "" || payload == "[DONE]" {
			continue
		}
		var chunk struct {
			Type    string     `json:"type"`
			Usage   *usageJSON `json:"usage"`
			Message *struct {
				Usage *usageJSON `json:"usage"`
			} `json:"message"`
			Response *struct {
				Usage *usageJSON `json:"usage"`
			} `json:"response"`
		}
		if err := json.Unmarshal([]byte(payload), &chunk); err != nil {
			continue
		}
		switch {
		case chunk.Type == "message_start" && chunk.Message != nil && chunk.Message.Usage != nil:
			anthropicIn = chunk.Message.Usage
		case chunk.Type == "message_delta" && chunk.Usage != nil:
			anthropicOut = chunk.Usage
		case chunk.Response != nil && chunk.Response.Usage != nil:
			last, found = chunk.Response.Usage.tokens(), true
		case chunk.Usage != nil:
			last, found = chunk.Usage.tokens(), true
		}
	}
	if anthropicIn != nil || anthropicOut != nil {
		merged := &usageJSON{}
		if anthropicIn != nil {
			*merged = *anthropicIn
		}
		if anthropicOut != nil {
			// message_delta carries the cumulative output count; when it also
			// repeats input counts, they match message_start's.
			merged.OutputTokens = anthropicOut.OutputTokens
			if anthropicOut.InputTokens > 0 {
				merged.InputTokens = anthropicOut.InputTokens
			}
		}
		return merged.tokens()
	}
	if found {
		return last
	}
	return recorder.Tokens{}
}

// upstreamBase is where an endpoint is forwarded: /v1/messages to the
// Anthropic upstream, everything else to ProviderURL.
func upstreamBase(cfg Config, endpoint string) string {
	if endpoint == "/v1/messages" {
		return anthropicURL(cfg)
	}
	return cfg.ProviderURL
}

func anthropicURL(cfg Config) string {
	if cfg.AnthropicURL != "" {
		return strings.TrimRight(cfg.AnthropicURL, "/")
	}
	return DefaultAnthropicURL
}

func vaultStore(ctx context.Context, vc *vault.Client, runID, name string, data []byte) (vault.Ref, error) {
	if vc == nil || data == nil {
		return vault.Ref{}, nil
	}
	key := runID + "/" + name
	return vc.Store(ctx, key, data)
}

func writeAIRRecord(w *recorder.Writer, runID string, span trace.Span, model, provider, endpoint string,
	reqRef, respRef vault.Ref, tokens recorder.Tokens, start time.Time, status, errMsg, configHash string) {

	if w == nil {
		return
	}

	traceID := ""
	if sc := span.SpanContext(); sc.HasTraceID() {
		traceID = sc.TraceID().String()
	}

	rec := recorder.Record{
		RunID:            runID,
		TraceID:          traceID,
		Timestamp:        start.UTC(),
		Model:            model,
		Provider:         provider,
		Endpoint:         endpoint,
		RequestVaultRef:  reqRef.URI,
		ResponseVaultRef: respRef.URI,
		RequestChecksum:  reqRef.Checksum,
		ResponseChecksum: respRef.Checksum,
		Tokens:           tokens,
		DurationMS:       time.Since(start).Milliseconds(),
		Status:           status,
		Error:            errMsg,
		ConfigHash:       configHash,
	}

	if err := w.Write(rec); err != nil {
		log.Printf("[%s] write AIR record: %v", runID, err)
	}
}

// extractSessionID derives a session identifier from the request.
// Checks X-Session-ID header first, then falls back to a hash of the API key.
func extractSessionID(r *http.Request) string {
	if sid := r.Header.Get("X-Session-ID"); sid != "" {
		return sid
	}
	auth := r.Header.Get("Authorization")
	if auth == "" {
		auth = r.Header.Get("X-Api-Key") // the Anthropic SDK's
	}
	if auth != "" {
		h := sha256.Sum256([]byte(auth))
		return fmt.Sprintf("auth_%x", h[:8])
	}
	return "anonymous"
}

// turn is one message or item of a conversation, in any API shape.
type turn struct {
	Role      string          `json:"role"`
	Type      string          `json:"type"` // Responses API: "function_call", "function_call_output", ...
	Content   json.RawMessage `json:"content"`
	Name      string          `json:"name"`      // Responses API function_call
	Arguments string          `json:"arguments"` // Responses API function_call
	ToolCalls []struct {
		Function struct {
			Name      string `json:"name"`
			Arguments string `json:"arguments"`
		} `json:"function"`
	} `json:"tool_calls"`
}

// part is one content block of a turn.
type part struct {
	Type  string          `json:"type"`
	Name  string          `json:"name"`
	Input json.RawMessage `json:"input"`
}

func (t turn) parts() []part {
	var parts []part
	_ = json.Unmarshal(t.Content, &parts) // a plain string has no parts
	return parts
}

// isToolResult reports whether the turn hands a tool's result to the model.
func (t turn) isToolResult() bool {
	if t.Role == "tool" || t.Type == "function_call_output" {
		return true
	}
	for _, p := range t.parts() {
		if p.Type == "tool_result" {
			return true
		}
	}
	return false
}

func (r chatRequest) turns() []turn {
	var turns []turn
	if json.Unmarshal(r.Messages, &turns) != nil || len(turns) == 0 {
		_ = json.Unmarshal(r.Input, &turns)
	}
	return turns
}

// newUserText is the user's message if this request brings a new one. While
// an agent works through its tools, every request repeats the same user
// message; that is progress, not a prompt loop, and gives "".
func (r chatRequest) newUserText() string {
	if turns := r.turns(); len(turns) > 0 {
		if last := turns[len(turns)-1]; last.Role != "user" || last.isToolResult() {
			return ""
		}
	}
	return r.promptText()
}

// newToolCalls are the calls whose results this request brings: those the
// agent made since the request before. Tools the request merely offers to the
// model are not calls.
func (r chatRequest) newToolCalls() []string {
	turns := r.turns()
	i := len(turns)
	for i > 0 && turns[i-1].isToolResult() {
		i--
	}
	if i == len(turns) {
		return nil
	}
	var calls []string
	for i > 0 && turns[i-1].Type == "function_call" {
		i--
		calls = append(calls, guardrails.ToolCallKey(turns[i].Name, turns[i].Arguments))
	}
	if len(calls) == 0 && i > 0 {
		for _, c := range turns[i-1].ToolCalls {
			calls = append(calls, guardrails.ToolCallKey(c.Function.Name, c.Function.Arguments))
		}
		for _, p := range turns[i-1].parts() {
			if p.Type == "tool_use" {
				calls = append(calls, guardrails.ToolCallKey(p.Name, string(p.Input)))
			}
		}
	}
	return calls
}

// extractPromptText pulls the last user message content from raw messages JSON.
func extractPromptText(messages json.RawMessage) string {
	if messages == nil {
		return ""
	}
	var msgs []struct {
		Role    string          `json:"role"`
		Content json.RawMessage `json:"content"`
	}
	if err := json.Unmarshal(messages, &msgs); err != nil {
		return ""
	}
	// Walk backwards to find the last user message.
	for i := len(msgs) - 1; i >= 0; i-- {
		if msgs[i].Role == "user" {
			// Content can be a string or an array of content parts.
			var text string
			if err := json.Unmarshal(msgs[i].Content, &text); err == nil {
				return text
			}
			// Try array of content parts.
			var parts []struct {
				Type string `json:"type"`
				Text string `json:"text"`
			}
			if err := json.Unmarshal(msgs[i].Content, &parts); err == nil {
				for _, p := range parts {
					if p.Type == "text" {
						return p.Text
					}
				}
			}
		}
	}
	return ""
}

// extractResponsesInput pulls the last user prompt from a Responses API
// input field, which is either a plain string or an array of messages whose
// content is a string or an array of typed parts.
func extractResponsesInput(input json.RawMessage) string {
	if input == nil {
		return ""
	}
	var text string
	if err := json.Unmarshal(input, &text); err == nil {
		return text
	}
	var items []struct {
		Role    string          `json:"role"`
		Content json.RawMessage `json:"content"`
	}
	if err := json.Unmarshal(input, &items); err != nil {
		return ""
	}
	for i := len(items) - 1; i >= 0; i-- {
		if items[i].Role != "user" {
			continue
		}
		var content string
		if err := json.Unmarshal(items[i].Content, &content); err == nil {
			return content
		}
		var parts []struct {
			Type string `json:"type"`
			Text string `json:"text"`
		}
		if err := json.Unmarshal(items[i].Content, &parts); err == nil {
			for _, p := range parts {
				if p.Type == "input_text" || p.Type == "text" {
					return p.Text
				}
			}
		}
	}
	return ""
}

// extractToolNames pulls tool names from the request body. Chat completions
// nest the name under "function"; the Responses API and the Anthropic
// Messages API put it at the top level of each tool.
func extractToolNames(body []byte) []string {
	var req struct {
		Tools []json.RawMessage `json:"tools"`
	}
	if err := json.Unmarshal(body, &req); err != nil {
		return nil
	}
	var names []string
	for _, raw := range req.Tools {
		if name := guardrails.ToolName(raw); name != "" {
			names = append(names, name)
		}
	}
	return names
}

func inferProvider(model, providerURL string) string {
	model = strings.ToLower(model)
	switch {
	case strings.HasPrefix(model, "gpt"), strings.HasPrefix(model, "o1"), strings.HasPrefix(model, "o3"),
		strings.HasPrefix(model, "o4"), strings.HasPrefix(model, "codex"), strings.HasPrefix(model, "chatgpt"),
		strings.HasPrefix(model, "dall-e"), strings.HasPrefix(model, "text-embedding"):
		return "openai"
	case strings.HasPrefix(model, "claude"), strings.Contains(model, "anthropic.claude"):
		return "anthropic"
	case strings.HasPrefix(model, "gemini"):
		return "google"
	case strings.HasPrefix(model, "mistral"), strings.HasPrefix(model, "mixtral"),
		strings.HasPrefix(model, "codestral"), strings.HasPrefix(model, "pixtral"):
		return "mistral"
	case strings.HasPrefix(model, "llama"), strings.HasPrefix(model, "meta-llama"):
		return "meta"
	case strings.HasPrefix(model, "deepseek"):
		return "deepseek"
	case strings.HasPrefix(model, "grok"):
		return "xai"
	case strings.HasPrefix(model, "command"), strings.HasPrefix(model, "embed-"),
		strings.HasPrefix(model, "rerank-"):
		return "cohere"
	case strings.HasPrefix(model, "qwen"):
		return "alibaba"
	case strings.Contains(providerURL, "openai.com"):
		return "openai"
	case strings.Contains(providerURL, "anthropic.com"):
		return "anthropic"
	case strings.Contains(providerURL, "groq.com"):
		return "groq"
	case strings.Contains(providerURL, "together.xyz"), strings.Contains(providerURL, "together.ai"):
		return "together"
	case strings.Contains(providerURL, "fireworks.ai"):
		return "fireworks"
	default:
		return "unknown"
	}
}

// handleAnalytics returns per-model performance stats as JSON.
// GET /v1/analytics — returns all models.
// GET /v1/analytics?model=gpt-4 — returns stats for a specific model.
func handleAnalytics(w http.ResponseWriter, r *http.Request, cfg Config) {
	if r.Method != http.MethodGet {
		http.Error(w, `{"error":"method not allowed"}`, http.StatusMethodNotAllowed)
		return
	}

	if cfg.Analytics == nil {
		http.Error(w, `{"error":"analytics not enabled"}`, http.StatusNotFound)
		return
	}

	w.Header().Set("Content-Type", "application/json")

	model := r.URL.Query().Get("model")
	if model != "" {
		stats := cfg.Analytics.GetModelStats(model)
		if stats == nil {
			http.Error(w, `{"error":"no data for model"}`, http.StatusNotFound)
			return
		}
		result := map[string]interface{}{
			"model":   stats.Model,
			"stats":   stats,
			"latency": stats.ComputeLatency(),
		}
		json.NewEncoder(w).Encode(result)
		return
	}

	// Return all models.
	allStats := cfg.Analytics.GetAllStats()
	result := map[string]interface{}{
		"models": allStats,
		"count":  len(allStats),
	}
	json.NewEncoder(w).Encode(result)
}

const (
	defaultRecordsLimit = 1000
	maxRecordsLimit     = 10000
)

// handleRecords serves what the CLI's runtime checks read, so a CLI on
// another machine sees what one beside the gateway sees: the newest AIR
// records (metadata, checksums and vault references; prompts and responses
// stay in the vault) and which runtime features are on.
// GET /v1/records?limit=N (default 1000, at most 10000).
func handleRecords(w http.ResponseWriter, r *http.Request, cfg Config) {
	if r.Method != http.MethodGet {
		http.Error(w, `{"error":"method not allowed"}`, http.StatusMethodNotAllowed)
		return
	}
	if cfg.Recorder == nil {
		http.Error(w, `{"error":"recording not enabled"}`, http.StatusNotFound)
		return
	}
	limit := defaultRecordsLimit
	if v := r.URL.Query().Get("limit"); v != "" {
		n, err := strconv.Atoi(v)
		if err != nil || n < 0 {
			http.Error(w, `{"error":"limit must be a non-negative integer"}`, http.StatusBadRequest)
			return
		}
		limit = n
	}
	if limit > maxRecordsLimit {
		limit = maxRecordsLimit
	}
	total, records, err := cfg.Recorder.Recent(limit)
	if err != nil {
		http.Error(w, `{"error":"could not read records"}`, http.StatusInternalServerError)
		return
	}
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(map[string]interface{}{
		"total":   total,
		"records": records,
		"features": map[string]bool{
			"vault":      cfg.Vault != nil,
			"guardrails": cfg.Guardrails != nil,
			"otel":       cfg.OTelEnabled,
			"chain":      cfg.Recorder.Chained(),
		},
	})
}

// handleAudit returns the audit chain status and compliance report.
// GET /v1/audit — chain integrity + compliance evaluation.
func handleAudit(w http.ResponseWriter, r *http.Request, cfg Config) {
	if r.Method != http.MethodGet {
		http.Error(w, `{"error":"method not allowed"}`, http.StatusMethodNotAllowed)
		return
	}

	if cfg.AuditChain == nil {
		http.Error(w, `{"error":"trust layer not enabled"}`, http.StatusNotFound)
		return
	}

	w.Header().Set("Content-Type", "application/json")

	// Verify chain integrity.
	valid, brokenAt, verifyErr := cfg.AuditChain.Verify()

	result := map[string]interface{}{
		"chain_length":    cfg.AuditChain.Len(),
		"chain_valid":     valid,
		"chain_broken_at": brokenAt,
	}
	if verifyErr != nil {
		result["chain_error"] = verifyErr.Error()
	}

	// Run compliance evaluation if guardrails config has frameworks.
	if cfg.Guardrails != nil && len(cfg.Guardrails.Trust.Compliance.Frameworks) > 0 {
		compCfg := trust.ComplianceConfig{
			Frameworks: cfg.Guardrails.Trust.Compliance.Frameworks,
		}
		hasVault := cfg.Vault != nil
		hasGuardrails := cfg.Guardrails != nil
		hasAnalytics := cfg.Analytics != nil
		report := trust.EvaluateComplianceWithAuth(compCfg, cfg.AuditChain.Len(), hasVault, hasGuardrails, hasAnalytics, cfg.GatewayKey != "")
		result["compliance"] = report
	}

	json.NewEncoder(w).Encode(result)
}

// handleAuditExport generates a full evidence package for regulators.
// GET /v1/audit/export — returns a signed evidence package JSON.
func handleAuditExport(w http.ResponseWriter, r *http.Request, cfg Config) {
	if r.Method != http.MethodGet {
		http.Error(w, `{"error":"method not allowed"}`, http.StatusMethodNotAllowed)
		return
	}

	if cfg.AuditChain == nil {
		http.Error(w, `{"error":"trust layer not enabled"}`, http.StatusNotFound)
		return
	}

	w.Header().Set("Content-Type", "application/json")

	// Build compliance report.
	var compliance *trust.ComplianceReport
	if cfg.Guardrails != nil && len(cfg.Guardrails.Trust.Compliance.Frameworks) > 0 {
		compCfg := trust.ComplianceConfig{
			Frameworks: cfg.Guardrails.Trust.Compliance.Frameworks,
		}
		hasVault := cfg.Vault != nil
		hasGuardrails := cfg.Guardrails != nil
		hasAnalytics := cfg.Analytics != nil
		compliance = trust.EvaluateComplianceWithAuth(compCfg, cfg.AuditChain.Len(), hasVault, hasGuardrails, hasAnalytics, cfg.GatewayKey != "")
	}

	// Get signing key from guardrails config.
	signingKey := ""
	if cfg.Guardrails != nil {
		signingKey = cfg.Guardrails.Trust.SigningKey
	}

	gatewayID := "air-blackbox-gateway"
	pkg := trust.GenerateEvidencePackage(cfg.AuditChain, compliance, gatewayID, signingKey)

	json.NewEncoder(w).Encode(pkg)
}

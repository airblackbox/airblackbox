package guardrails

import (
	"bytes"
	"encoding/json"
	"regexp"
)

var (
	// SSN: XXX-XX-XXXX
	ssnRegex = regexp.MustCompile(`\b\d{3}-\d{2}-\d{4}\b`)

	// Card candidates: 13-19 digits with optional spaces/dashes. isCard then
	// rules out the timestamps and order numbers that also look like this.
	ccRegex = regexp.MustCompile(`\b(?:\d[ -]*?){13,19}\b`)

	// Email: standard pattern
	emailRegex = regexp.MustCompile(`\b[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}\b`)

	// US phone: (XXX) XXX-XXXX, XXX-XXX-XXXX, XXX.XXX.XXXX
	phoneRegex = regexp.MustCompile(`\b(?:\(\d{3}\)\s?|\d{3}[-.])\d{3}[-.]?\d{4}\b`)
)

// checkPII scans text for personally identifiable information.
// Returns (blocked, redactedText).
//   - If cfg.RedactMode == "block" and PII is found, blocked=true (reject the request).
//   - If cfg.RedactMode == "redact" and PII is found, the text is returned with PII replaced.
//   - If no PII is found, returns (false, original text).
func checkPII(cfg PIIConfig, text string) (bool, string) {
	if !cfg.Enabled || text == "" {
		return false, text
	}

	found := false
	redacted := text

	if cfg.BlockSSN && ssnRegex.MatchString(redacted) {
		found = true
		redacted = ssnRegex.ReplaceAllString(redacted, "[SSN]")
	}

	if cfg.BlockCC {
		redacted = ccRegex.ReplaceAllStringFunc(redacted, func(m string) string {
			if !isCard(m) {
				return m
			}
			found = true
			return "[CC]"
		})
	}

	if cfg.BlockEmail && emailRegex.MatchString(redacted) {
		found = true
		redacted = emailRegex.ReplaceAllString(redacted, "[EMAIL]")
	}

	if cfg.BlockPhone && phoneRegex.MatchString(redacted) {
		found = true
		redacted = phoneRegex.ReplaceAllString(redacted, "[PHONE]")
	}

	if found && cfg.RedactMode == "block" {
		return true, text // blocked — return original for error context
	}

	return false, redacted
}

// isCard reports whether a run of digits can be a payment card number: the
// first digit of a card network, and a valid check digit (Luhn).
func isCard(s string) bool {
	sum, n, first := 0, 0, byte(0)
	for i := len(s) - 1; i >= 0; i-- {
		if s[i] < '0' || s[i] > '9' {
			continue
		}
		d := int(s[i] - '0')
		if n%2 == 1 {
			if d *= 2; d > 9 {
				d -= 9
			}
		}
		sum += d
		n++
		first = s[i]
	}
	return first >= '2' && first <= '6' && sum%10 == 0
}

// redactBody applies the PII policy to every piece of text in a request, in
// any of the three API shapes. The whole conversation is covered, not only
// the newest prompt: clients resend the history on each turn, so a number
// redacted once would otherwise reach the provider on the next call.
//
// It returns (true, nil) if the policy blocks the request, and a nil body if
// nothing had to change.
func redactBody(cfg PIIConfig, body []byte) (blocked bool, redacted []byte) {
	dec := json.NewDecoder(bytes.NewReader(body))
	dec.UseNumber() // numbers pass through exactly as sent
	var req map[string]interface{}
	if err := dec.Decode(&req); err != nil {
		return false, nil
	}
	s := piiScan{cfg: cfg}
	for _, key := range []string{"messages", "input", "system", "instructions", "prompt"} {
		if v, ok := req[key]; ok {
			req[key] = s.walk(v, true, false)
		}
	}
	if s.blocked {
		return true, nil
	}
	if !s.changed {
		return false, nil
	}
	var out bytes.Buffer
	enc := json.NewEncoder(&out)
	enc.SetEscapeHTML(false)
	if err := enc.Encode(req); err != nil {
		return false, nil
	}
	return false, bytes.TrimSpace(out.Bytes())
}

type piiScan struct {
	cfg              PIIConfig
	blocked, changed bool
}

// walk redacts the strings under v that hold text. isText says whether a
// string directly here is text; all makes every string below count (the
// arguments of a tool call). Other strings, such as ids, image data and
// signed thinking blocks, must reach the provider unchanged.
func (s *piiScan) walk(v interface{}, isText, all bool) interface{} {
	switch x := v.(type) {
	case string:
		if !isText && !all {
			return x
		}
		blocked, redacted := checkPII(s.cfg, x)
		s.blocked = s.blocked || blocked
		s.changed = s.changed || redacted != x
		return redacted
	case []interface{}:
		for i := range x {
			x[i] = s.walk(x[i], isText, all)
		}
	case map[string]interface{}:
		for k, val := range x {
			switch k {
			case "content", "text", "output", "arguments":
				x[k] = s.walk(val, true, all)
			case "input": // an Anthropic tool_use block's arguments
				x[k] = s.walk(val, true, true)
			default:
				x[k] = s.walk(val, false, all)
			}
		}
	}
	return v
}

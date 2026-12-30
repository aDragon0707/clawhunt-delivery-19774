package main

import "example.invalid/inspection/store"

// Rebuild a compact index on each snapshot. A nonempty set of blockers
// forbids release. A transition table distinguishes replays from conflicts.
type position struct{ lot, sample string }

var outcomes = map[string]map[string]string{
	"pending":   {"pass": "passed", "cancel": "cancelled"},
	"cancelled": {"cancel": "cancelled"},
	"passed":    {"pass": "passed"},
}

func (a *API) mutate(l *store.Lot, op string, input Input, trace string) (int, string) {
	owner := map[string]position{}
	for _, x := range a.lots {
		for _, s := range x.Samples {
			for _, r := range s.Reviews {
				owner[r.ID] = position{x.ID, s.ID}
			}
		}
	}
	samples := map[string]*store.Sample{}
	open := map[string]bool{}
	tickets := map[string]*store.Review{}
	blocks := 0
	for i := range l.Samples {
		s := &l.Samples[i]
		samples[s.ID] = s
		for j := range s.Reviews {
			r := &s.Reviews[j]
			tickets[r.ID] = r
			if r.State == "pending" {
				open[s.ID] = true
			}
			if r.State == "pending" || (j == len(s.Reviews)-1 && r.State != "passed") {
				blocks++
			}
		}
	}
	if op == "release" {
		if blocks != 0 {
			return 409, "unresolved"
		}
		l.Released = true
		return 200, ""
	}
	s := samples[input.Sample]
	if s == nil {
		return 404, "unknown sample"
	}
	own, exists := owner[input.ID]
	here := position{l.ID, s.ID}
	if op == "review" {
		switch {
		case l.Released || (exists && own != here):
			return 409, "conflict"
		case exists:
			return 200, ""
		case open[s.ID]:
			return 409, "busy"
		}
		s.Reviews = append(s.Reviews, store.Review{ID: input.ID, State: "pending", Dispatch: true})
		return 200, ""
	}
	if !exists || own != here || (op != "cancel" && op != "pass") {
		return 404, "unknown request"
	}
	r := tickets[input.ID]
	next, ok := outcomes[r.State][op]
	if !ok {
		return 409, "closed"
	}
	if next != r.State {
		if trace == "" {
			trace = r.ID
		}
		*r = store.Review{ID: r.ID, State: next, Notice: trace}
	}
	return 200, ""
}

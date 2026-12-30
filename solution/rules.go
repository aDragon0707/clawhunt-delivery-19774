package main

import "example.invalid/inspection/store"

func hasOpen(s store.Sample) bool {
	for _, r := range s.Reviews {
		if r.State == "pending" {
			return true
		}
	}
	return false
}

// Earlier v1 writers could append a new job even while one was open.
func ready(l *store.Lot) bool {
	for _, s := range l.Samples {
		n := len(s.Reviews)
		if hasOpen(s) || (n > 0 && s.Reviews[n-1].State != "passed") {
			return false
		}
	}
	return true
}

func (a *API) schedule(l *store.Lot, s *store.Sample, in Input) (int, string) {
	if l.Released {
		return 409, "released"
	}
	for _, other := range a.lots {
		for _, item := range other.Samples {
			for _, r := range item.Reviews {
				if r.ID != in.ID {
					continue
				}
				if other.ID == l.ID && item.ID == s.ID {
					return 200, ""
				}
				return 409, "id taken"
			}
		}
	}
	if hasOpen(*s) {
		return 409, "in progress"
	}
	s.Reviews = append(s.Reviews, store.Review{ID: in.ID, State: "pending", Dispatch: true})
	return 200, ""
}

func (a *API) mutate(l *store.Lot, action string, in Input, trace string) (int, string) {
	switch action {
	case "release":
		if !ready(l) {
			return 409, "review required"
		}
		l.Released = true
		return 200, ""
	case "review":
		for i := range l.Samples {
			if l.Samples[i].ID == in.Sample {
				return a.schedule(l, &l.Samples[i], in)
			}
		}
	case "pass", "cancel":
		r := find(l, in)
		if r == nil {
			return 404, "missing"
		}
		target := "passed"
		if action == "cancel" {
			target = "cancelled"
		}
		if r.State == target {
			return 200, ""
		}
		if r.State != "pending" {
			return 409, "terminal"
		}
		if trace == "" {
			trace = in.ID
		}
		r.Dispatch = false
		r.State = target
		r.Notice = trace
		return 200, ""
	}
	return 404, "missing"
}

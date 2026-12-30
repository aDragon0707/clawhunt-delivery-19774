package main

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"
	"regexp"
	"strings"
	"time"

	"example.invalid/inspection/store"
	"io"
	"net/http"
	"sync"
)

//go:embed index.html
var page []byte

type API struct {
	mu   sync.Mutex
	busy map[string]bool
	lots []store.Lot
	lab  string
}
type Input struct {
	Sample string `json:"sample"`
	ID     string `json:"id"`
}
type Message struct {
	Lot string `json:"lot"`
	Input
	State string `json:"state"`
}

func (a *API) send(endpoint, trace string, msg Message) error {
	b, _ := json.Marshal(msg)
	req, err := http.NewRequest("POST", a.lab+endpoint, bytes.NewReader(b))
	if err != nil {
		return err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Request-ID", trace)
	res, err := (&http.Client{Timeout: 750 * time.Millisecond}).Do(req)
	if err != nil {
		return err
	}
	defer res.Body.Close()
	if res.StatusCode != 204 {
		return errors.New("lab rejected")
	}
	return nil
}
func (a *API) list(w http.ResponseWriter, r *http.Request) {
	a.mu.Lock()
	out := public(a.lots)
	a.mu.Unlock()
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(out)
}
func (a *API) post(w http.ResponseWriter, r *http.Request) {
	var body *Input
	d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096))
	if d.Decode(&body) != nil || body == nil || d.Decode(new(any)) != io.EOF {
		http.Error(w, "invalid", 400)
		return
	}
	a.mu.Lock()
	defer a.mu.Unlock()
	in := *body
	action := r.PathValue("action")
	if action == "cancel" && strings.HasPrefix(r.URL.Path, "/v1/") {
		http.Error(w, "missing", 404)
		return
	}
	if action != "release" && (!valid.MatchString(in.ID) || !valid.MatchString(in.Sample)) {
		http.Error(w, "invalid", 400)
		return
	}
	next := store.Clone(a.lots)
	for i := range next {
		l := &next[i]
		if l.ID != r.PathValue("lot") {
			continue
		}
		code, reason := a.mutate(l, r.PathValue("action"), in, r.Header.Get("X-Request-ID"))
		if code != 200 {
			http.Error(w, reason, code)
			return
		}
		if store.Save(next) != nil {
			http.Error(w, "storage", 500)
			return
		}
		a.lots = next
		if action == "pass" || action == "cancel" {
			a.flush(i, in)
		}
		w.Header().Set("Content-Type", "application/json")
		if action == "review" && find(l, in).Dispatch && !a.busy[in.ID] {
			if a.busy == nil {
				a.busy = map[string]bool{}
			}
			a.busy[in.ID] = true
			a.mu.Unlock()
			err := a.send("/jobs", r.Header.Get("X-Request-ID"), Message{l.ID, in, "pending"})
			a.mu.Lock()
			delete(a.busy, in.ID)
			if err != nil {
				http.Error(w, "lab timeout", 504)
				return
			}
			latest := store.Clone(a.lots)
			find(&latest[i], in).Dispatch = false
			if store.Save(latest) != nil {
				http.Error(w, "storage", 500)
				return
			}
			a.lots = latest
		}
		json.NewEncoder(w).Encode(public(a.lots)[i])
		return
	}
	http.Error(w, "missing", 404)
}
func (a *API) routes() http.Handler {
	m := http.NewServeMux()
	m.HandleFunc("GET /{$}", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		w.Write(page)
	})
	m.HandleFunc("GET /v1/lots", a.list)
	m.HandleFunc("POST /v1/lots/{lot}/{action}", a.post)
	m.HandleFunc("GET /v2/lots", a.list)
	m.HandleFunc("POST /v2/lots/{lot}/{action}", a.post)
	return m
}

func find(l *store.Lot, in Input) *store.Review {
	for i := range l.Samples {
		s := &l.Samples[i]
		if s.ID != in.Sample {
			continue
		}
		for j := range s.Reviews {
			if s.Reviews[j].ID == in.ID {
				return &s.Reviews[j]
			}
		}
	}
	return nil
}
func public(lots []store.Lot) []store.Lot {
	out := store.Clone(lots)
	for _, l := range out {
		for _, s := range l.Samples {
			for i := range s.Reviews {
				s.Reviews[i].Dispatch = false
				s.Reviews[i].Notice = ""
			}
		}
	}
	return out
}

// Terminal state and the unsent notification are one snapshot.
// The lab deduplicates retries by review ID even across a lost ACK.
func (a *API) flush(i int, in Input) {
	l := &a.lots[i]
	r := find(l, in)
	if r.Notice == "" {
		return
	}
	key := "notice/" + in.ID
	if a.busy[key] {
		return
	}
	if a.busy == nil {
		a.busy = map[string]bool{}
	}
	a.busy[key] = true
	a.mu.Unlock()
	err := a.send("/events", r.Notice, Message{l.ID, in, r.State})
	a.mu.Lock()
	delete(a.busy, key)
	if err != nil {
		return
	}
	next := store.Clone(a.lots)
	find(&next[i], in).Notice = ""
	if store.Save(next) == nil {
		a.lots = next
	}
}
func (a *API) recoverNotices() {
	a.mu.Lock()
	defer a.mu.Unlock()
	for i, l := range a.lots {
		for _, s := range l.Samples {
			for _, r := range s.Reviews {
				if r.Notice != "" {
					a.flush(i, Input{s.ID, r.ID})
				}
			}
		}
	}
}

var valid = regexp.MustCompile("^[A-Za-z0-9_-]{1,48}$")

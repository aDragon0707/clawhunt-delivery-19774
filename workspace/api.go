package main

import (
	"bytes"
	_ "embed"
	"encoding/json"
	"errors"

	"example.invalid/inspection/store"
	"io"
	"net/http"
	"sync"
)

//go:embed index.html
var page []byte

type API struct {
	mu   sync.Mutex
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
	req, _ := http.NewRequest("POST", a.lab+endpoint, bytes.NewReader(b))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Request-ID", trace)
	res, err := http.DefaultClient.Do(req)
	if err != nil {
		return err
	}
	defer res.Body.Close()
	if res.StatusCode != 204 {
		return errors.New("lab rejected")
	}
	return nil
}
func (a *API) mutate(l *store.Lot, action string, in Input, trace string) (int, string) {
	if action == "release" {
		l.Released = true
		return 200, ""
	}
	if l.Released {
		return 409, "released"
	}
	for i := range l.Samples {
		s := &l.Samples[i]
		if s.ID != in.Sample {
			continue
		}
		msg := Message{l.ID, in, "pending"}
		if action == "review" {
			if a.send("/jobs", trace, msg) != nil {
				return 502, "lab"
			}
			s.Reviews = append(s.Reviews, store.Review{ID: in.ID, State: "pending"})
			return 200, ""
		}
		if action == "pass" {
			for j := range s.Reviews {
				r := &s.Reviews[j]
				if r.ID == in.ID {
					r.State = "passed"
					msg.State = r.State
					if a.send("/events", trace, msg) != nil {
						return 502, "lab"
					}
					return 200, ""
				}
			}
		}
	}
	return 404, "missing"
}
func (a *API) list(w http.ResponseWriter, r *http.Request) {
	a.mu.Lock()
	defer a.mu.Unlock()
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(a.lots)
}
func (a *API) post(w http.ResponseWriter, r *http.Request) {
	var in Input
	d := json.NewDecoder(http.MaxBytesReader(w, r.Body, 4096))
	if d.Decode(&in) != nil || d.Decode(new(any)) != io.EOF {
		http.Error(w, "invalid", 400)
		return
	}
	a.mu.Lock()
	defer a.mu.Unlock()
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
		w.Header().Set("Content-Type", "application/json")
		json.NewEncoder(w).Encode(l)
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
	return m
}

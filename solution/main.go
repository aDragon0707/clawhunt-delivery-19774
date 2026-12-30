package main

import (
	"example.invalid/inspection/store"
	"flag"
	"log"
	"net"
	"net/http"
	"os"
	"time"
)

func main() {
	lab := flag.String("lab", "", "lab origin")
	flag.Parse()
	lots, err := store.Load()
	if err != nil {
		log.Fatal(err)
	}
	a := &API{lots: lots, lab: *lab}
	a.recoverNotices()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		log.Fatal(err)
	}
	srv := http.Server{Handler: a.routes(), ReadHeaderTimeout: 3 * time.Second}
	if err = os.WriteFile("address", []byte("http://"+ln.Addr().String()), 0600); err != nil {
		log.Fatal(err)
	}
	log.Fatal(srv.Serve(ln))
}

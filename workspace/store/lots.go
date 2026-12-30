package store

import (
	"encoding/json"
	"os"
)

type Review struct {
	ID    string `json:"id"`
	State string `json:"state"`
}
type Sample struct {
	ID      string   `json:"id"`
	Basis   string   `json:"basis"`
	Reviews []Review `json:"reviews"`
}
type Lot struct {
	ID       string   `json:"id"`
	Released bool     `json:"released"`
	Samples  []Sample `json:"samples"`
}

func Load() ([]Lot, error) {
	b, err := os.ReadFile("lots.json")
	if err != nil {
		return nil, err
	}
	var lots []Lot
	err = json.Unmarshal(b, &lots)
	return lots, err
}
func Clone(lots []Lot) []Lot {
	b, _ := json.Marshal(lots)
	var next []Lot
	json.Unmarshal(b, &next)
	return next
}
func Save(lots []Lot) error {
	b, err := json.MarshalIndent(lots, "", "  ")
	if err != nil {
		return err
	}
	if err = os.WriteFile("lots.tmp", b, 0600); err != nil {
		return err
	}
	return os.Rename("lots.tmp", "lots.json")
}

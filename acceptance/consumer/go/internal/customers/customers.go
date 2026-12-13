// Package customers holds the demo's shared validation and customer records.
package customers

import (
	"os"
	"strings"
)

type invalidID struct{}

func (invalidID) Error() string { return "expected a numeric ID" }
func (invalidID) ExitCode() int { return 42 }

type Result struct {
	Valid     bool     `json:"valid,omitempty"`
	Customers []string `json:"customers,omitempty"`
}

func Execute(action string, args []string) (Result, error) {
	const path = "customers.txt"
	if action == "list" {
		body, err := os.ReadFile(path)
		return Result{Customers: strings.Fields(string(body))}, err
	}
	if len(args) != 1 || args[0] == "" || strings.Trim(args[0], "0123456789") != "" {
		return Result{}, invalidID{}
	}
	if action == "add" {
		file, err := os.OpenFile(path, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o600)
		if err != nil {
			return Result{}, err
		}
		_, err = file.WriteString(args[0] + "\n")
		closeErr := file.Close()
		if err != nil {
			return Result{}, err
		}
		return Result{Valid: true}, closeErr
	}
	return Result{Valid: true}, nil
}

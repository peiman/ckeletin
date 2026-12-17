// Call business functions without a CLI, renderer or terminal.
package main

import (
	"io"

	"example.org/demo/.ckeletin/pkg/progress"
	"example.org/demo/internal/customers"
	"example.org/demo/internal/ping"
	"github.com/rs/zerolog/log"
)

func require(ok bool) {
	if !ok {
		panic("unexpected business result")
	}
}

func main() {
	// Keep the audit sink separate. Neither process stream is redirected here.
	log.Logger = log.Output(io.Discard)
	var reports progress.Recorder
	good := ping.NewExecutor(ping.Config{Message: "hello", Color: "green"}, nil)
	result, err := good.Execute(&reports)
	require(err == nil && result.Message == "hello")
	require(len(reports.Events) == 1 && reports.Events[0].Kind == "step")
	bad := ping.NewExecutor(ping.Config{Color: "invalid"}, nil)
	_, err = bad.Execute(&reports)
	require(err != nil && len(reports.Events) == 3 && reports.Events[2].Kind == "warn")

	added, err := customers.Execute("add", []string{"456"})
	require(err == nil && added.Valid)
	list, err := customers.Execute("list", nil)
	require(err == nil && len(list.Customers) == 1 && list.Customers[0] == "456")
	_, err = customers.Execute("validate", []string{"bad"})
	require(err != nil && err.Error() == "expected a numeric ID")
}

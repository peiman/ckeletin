// Feed a catalog through the pinned Go types without adding experimental fields.
package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"

	"github.com/peiman/ckeletin-go/.ckeletin/pkg/catalog"
)

func main() {
	raw, err := io.ReadAll(os.Stdin)
	if err != nil {
		panic(err)
	}
	in := json.NewDecoder(bytes.NewReader(raw))
	forward := len(os.Args) > 1 && os.Args[1] == "forward"
	if len(os.Args) > 1 && !forward {
		in.DisallowUnknownFields()
	}
	var tree catalog.Catalog
	if err := in.Decode(&tree); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	// A relay can inspect the typed tree and still pass on the original JSON.
	var out any = tree
	if forward {
		out = json.RawMessage(raw)
	}
	if err := json.NewEncoder(os.Stdout).Encode(out); err != nil {
		panic(err)
	}
}

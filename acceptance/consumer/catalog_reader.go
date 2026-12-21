// Feed a catalog through the pinned Go types without teaching them about groups.
package main

import (
	"encoding/json"
	"fmt"
	"os"

	"github.com/peiman/ckeletin-go/.ckeletin/pkg/catalog"
)

func main() {
	in := json.NewDecoder(os.Stdin)
	if len(os.Args) > 1 {
		in.DisallowUnknownFields()
	}
	var tree catalog.Catalog
	if err := in.Decode(&tree); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if err := json.NewEncoder(os.Stdout).Encode(tree); err != nil {
		panic(err)
	}
}

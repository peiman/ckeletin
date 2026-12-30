// Inspect the pinned reference from a separate process. Use Cobra's effective
// flag sets and provenance, without using the catalog writer or its types.
package main

import (
	"encoding/json"
	"log"
	"os"
	"slices"
	"strings"

	"github.com/peiman/ckeletin-go/cmd"
	"github.com/spf13/cobra"
	"github.com/spf13/pflag"
)

type object = map[string]any

func inspect(c *cobra.Command, path []string, exits *[]object) object {
	if c.DisableFlagParsing || c.TraverseChildren || c.Deprecated != "" || len(c.Aliases) > 0 {
		log.Fatalf("reassess reference parser at %v", path)
	}
	c.InitDefaultHelpFlag() // merges inherited options into Flags()
	c.InitDefaultVersionFlag()
	entry := object{"name": c.Name(), "description": c.Short}
	flags, controls := []object{}, []object{}
	c.Flags().VisitAll(func(f *pflag.Flag) {
		if f.Hidden {
			return
		}
		if c.HasParent() && c.Root().PersistentFlags().Lookup(f.Name) == f {
			return // same instance, reported once at the root
		}
		flag := object{
			"long": f.Name, "description": f.Usage, "takes_value": f.NoOptDefVal == "",
			"required": slices.Equal(f.Annotations[cobra.BashCompOneRequiredFlag], []string{"true"}),
		}
		if f.Shorthand != "" {
			flag["short"] = f.Shorthand
		}
		if f.NoOptDefVal == "" && f.DefValue != "" {
			flag["default"] = f.DefValue
		}
		switch {
		case len(f.Annotations[cobra.FlagSetByCobraAnnotation]) > 0:
			controls = append(controls, flag)
		case !c.HasParent() && c.PersistentFlags().Lookup(f.Name) == nil:
			locals, _ := entry["root_flags"].([]object)
			entry["root_flags"] = append(locals, flag)
		case c.HasParent() && c.PersistentFlags().Lookup(f.Name) != nil:
			log.Fatalf("reassess nested persistent flag %s", f.Name)
		default:
			flags = append(flags, flag)
		}
	})
	if c.HasParent() {
		entry["flags"] = flags
	} else {
		entry["global_flags"] = flags
	}
	// The reference registers one optional completion argument. The caller
	// also checks its actual bounds and choices against the executable.
	if len(c.ValidArgs) > 0 {
		name := c.Annotations["ckeletin.positional.optional"]
		if name == "" || !slices.Equal(path, []string{"completion"}) {
			log.Fatalf("reassess arguments at %v", path)
		}
		values := []string{}
		for _, raw := range c.ValidArgs {
			value, _, _ := strings.Cut(raw, "\t")
			values = append(values, value)
		}
		entry["positional_args"] = []object{{"name": name, "required": false, "possible_values": values}}
	}
	children, topics := []object{}, []object{}
	for _, child := range c.Commands() {
		if child.Hidden {
			continue
		}
		node := inspect(child, append(slices.Clone(path), child.Name()), exits)
		if !c.HasParent() && child.Name() == "help" {
			topics = append(topics, node)
		} else {
			children = append(children, node)
		}
	}
	entry["commands"] = children
	*exits = append(*exits, object{"path": path, "flags": controls, "commands": topics})
	return entry
}

func main() {
	root := cmd.RootCmd
	root.InitDefaultHelpCmd()
	var exits []object
	tree := inspect(root, []string{}, &exits)
	tree["parser_exits"] = exits
	if err := json.NewEncoder(os.Stdout).Encode(tree); err != nil {
		log.Fatal(err)
	}
}

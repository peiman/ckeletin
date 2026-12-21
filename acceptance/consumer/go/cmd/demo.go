// ckeletin:allow-custom-command — two parents share one set of nested validation commands.
package cmd

import (
	"example.org/demo/internal/customers"
	"example.org/demo/internal/ui"
	"github.com/spf13/cobra"
)

func idCommand(name, description string) *cobra.Command {
	return &cobra.Command{Use: name + " ID", Short: description, Args: cobra.ExactArgs(1), RunE: runDemo}
}

func init() {
	customer := &cobra.Command{Use: "customer", Short: "Customer records"}
	invoice := &cobra.Command{Use: "invoice", Short: "Invoice records"}
	customer.AddCommand(
		idCommand("add", "Save a customer"),
		&cobra.Command{Use: "list", Short: "Show customers", Args: cobra.NoArgs, RunE: runDemo},
	)
	for _, parent := range []*cobra.Command{customer, invoice} {
		parent.AddCommand(idCommand("validate", "Check a numeric ID"))
		MustAddToRoot(parent)
	}
}

func runDemo(cmd *cobra.Command, args []string) error {
	result, err := customers.Execute(cmd.Name(), args)
	if err != nil {
		return err
	}
	return ui.RenderSuccess(cmd.OutOrStdout(), "OK", result)
}

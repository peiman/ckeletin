// ckeletin:allow-custom-command — two parents share one set of nested validation commands.
package cmd

import (
	"example.org/demo/internal/customers"
	"example.org/demo/internal/ui"
	"github.com/spf13/cobra"
)

func init() {
	customer := &cobra.Command{Use: "customer", Short: "Customer records"}
	invoice := &cobra.Command{Use: "invoice", Short: "Invoice records"}
	customer.AddCommand(
		&cobra.Command{Use: "add ID", Short: "Save a customer", Args: cobra.ExactArgs(1), RunE: runDemo},
		&cobra.Command{Use: "list", Short: "Show customers", Args: cobra.NoArgs, RunE: runDemo},
	)
	for _, parent := range []*cobra.Command{customer, invoice} {
		parent.AddCommand(&cobra.Command{
			Use: "validate ID", Short: "Check a numeric ID", Args: cobra.ExactArgs(1), RunE: runDemo,
		})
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

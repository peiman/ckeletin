// Run this file alone against the unpacked Go reference module.
package consumer_test

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"reflect"
	"testing"

	"github.com/peiman/ckeletin-go/.ckeletin/pkg/output"
	"github.com/peiman/ckeletin-go/.ckeletin/pkg/render"
	"github.com/spf13/cobra"
)

func TestRenderingCompatibility(t *testing.T) {
	if !errors.Is(output.Rendered(7), render.ErrRendered) {
		t.Fatal("incompatible rendered-error sentinel")
	}
	want := map[string]any{
		"status": "error", "command": "inspect", "data": nil,
		"error": map[string]any{"message": "refused", "code": nil},
	}
	for _, write := range []func(io.Writer, output.JSONEnvelope) error{output.RenderJSON, render.RenderJSON} {
		var stdout, stderr bytes.Buffer
		root := &cobra.Command{Use: "consumer"}
		root.SetArgs([]string{"inspect"})
		root.SetOut(&stdout)
		root.SetErr(&stderr)
		output.SetOutputMode("json")
		var audits int
		output.SetFailureLog(func(err error, name string, code int) {
			audits++
			if err.Error() != "refused" || name != "inspect" || code != 1 {
				t.Errorf("unexpected audit: %v %s %d", err, name, code)
			}
		})
		root.AddCommand(&cobra.Command{Use: "inspect", RunE: func(cmd *cobra.Command, args []string) error {
			output.SetCommandFrom(cmd)
			if !render.IsJSONMode() {
				t.Error("renderer did not see the selected mode")
			}
			return write(cmd.OutOrStdout(), render.JSONEnvelope{
				Command: render.CommandName(), Status: "error", Error: &output.JSONError{Message: "refused"},
			})
		}})
		code := output.Execute(root)
		var got map[string]any
		if err := json.Unmarshal(stdout.Bytes(), &got); err != nil || !reflect.DeepEqual(got, want) {
			t.Fatalf("want one matching envelope, got %q", stdout.String())
		}
		if code != 1 || audits != 1 || stderr.Len() != 0 {
			t.Fatalf("exit %d, audits %d, stderr %q", code, audits, stderr.String())
		}
	}
}

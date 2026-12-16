// Render reference scripts through Cobra without invoking the demo's output
// code. Run from the generated Go module, with a scratch output directory.
package main

import (
	"log"
	"os"
	"path/filepath"

	"example.org/demo/cmd"
)

func must(err error) {
	if err != nil {
		log.Fatal(err)
	}
}

func main() {
	root := cmd.RootCmd
	root.InitDefaultHelpCmd()
	completion, _, err := root.Find([]string{"completion"})
	must(err)
	completion.InitDefaultHelpFlag()
	root.InitDefaultVersionFlag()
	dir := os.Args[1]
	must(root.GenBashCompletionFile(filepath.Join(dir, "bash")))
	must(root.GenZshCompletionFile(filepath.Join(dir, "zsh")))
	must(root.GenFishCompletionFile(filepath.Join(dir, "fish"), true))
	must(root.GenPowerShellCompletionFileWithDesc(filepath.Join(dir, "powershell")))
}

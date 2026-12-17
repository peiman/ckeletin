package main

import (
	"bytes"
	"errors"
	"fmt"
	"os"

	"github.com/peiman/ckeletin-go/.ckeletin/pkg/render"
)

var denied = errors.New("writer denied")

type failing struct{}

func (failing) Write([]byte) (int, error) { return 0, denied }

func main() {
	var first, second bytes.Buffer
	message := render.JSONEnvelope{Command: "probe", Status: "success", Data: "first"}
	if err := render.RenderJSON(&first, message); err != nil {
		panic(err)
	}
	if first.Len() == 0 {
		fmt.Fprintln(os.Stderr, "TEST-003 writer bypassed")
		os.Exit(42)
	}
	if !errors.Is(render.RenderJSON(failing{}, message), denied) {
		panic("missing writer error")
	}
	message.Data = "second"
	if err := render.RenderJSON(&second, message); err != nil {
		panic(err)
	}
	fmt.Printf("[%s,%s]\n", first.Bytes(), second.Bytes())
}

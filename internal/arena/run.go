package arena

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"syscall"
	"time"
)

// RunConfig is shared by every contestant in an arena run: same model, same endpoint (through
// the metering proxy), same call budget per task, same wall-clock limit.
type RunConfig struct {
	ProxyBaseURL string
	Model        string
	WallClock    time.Duration
	// Anthropic means the upstream is Anthropic's Messages API, which contestants speak natively.
	Anthropic bool
	// MemoryMax caps the memory of each contestant's whole process tree (for example "8G");
	// empty means no cap. See capMemory.
	MemoryMax string
}

// MemoryCapAvailable reports whether contestants can be given a memory cap on this machine: a
// systemd user session that accepts transient scopes.
func MemoryCapAvailable() bool {
	bin, err := exec.LookPath("systemd-run")
	if err != nil {
		return false
	}
	return exec.Command(bin, "--user", "--scope", "--quiet", "--collect", "--", "true").Run() == nil
}

// capMemory makes cmd run in a transient systemd scope limited to max memory, with no swap, so a
// contestant that loads a huge model or leaks is killed instead of exhausting the operator's
// machine (one image task's script reached 13.6 GB). The scope covers every process the
// contestant starts. It is a no-op when max is empty or systemd-run is missing.
func capMemory(cmd *exec.Cmd, max string) {
	if strings.TrimSpace(max) == "" {
		return
	}
	bin, err := exec.LookPath("systemd-run")
	if err != nil {
		return
	}
	cmd.Args = append([]string{bin, "--user", "--scope", "--quiet", "--collect",
		"-p", "MemoryMax=" + max, "-p", "MemorySwapMax=0", "--", cmd.Path}, cmd.Args[1:]...)
	cmd.Path = bin
}

// preparer is implemented by contestants that need untimed setup before an attempt (for example
// first-run initialisation that a normal installation has already done). Prepare runs while the
// proxy is in warm-up mode; the returned run is what gets timed and metered.
type preparer interface {
	Prepare(ctx context.Context, cfg RunConfig, task Task, dir string) (run func(ctx context.Context, dir string) (string, error), cleanup func(), err error)
}

// Contestant runs one task in dir and returns when the agent stops.
type Contestant interface {
	Name() string
	Version() string
	Run(ctx context.Context, cfg RunConfig, task Task, dir string) (stdout string, err error)
}

// SomaContestant runs `soma ask` (isolated workspace, applied to the project on completion).
type SomaContestant struct {
	Bin      string
	MaxTurns int
	// Env is extra KEY=VALUE settings for soma (e.g. SOMA_REASONING_EFFORT=low), for comparing
	// configurations. It cannot carry credentials: the proxy address and model always win.
	Env []string
}

// somaToolsPythonPath is where a task's Python libraries appear inside soma's sandbox.
const somaToolsPythonPath = "/opt/arena-pylib"

func (c SomaContestant) Name() string { return "soma" }

func (c SomaContestant) Version() string {
	out, err := exec.Command(c.Bin, "version").CombinedOutput()
	if err != nil {
		return "unknown"
	}
	return strings.TrimSpace(string(out))
}

func (c SomaContestant) Run(ctx context.Context, cfg RunConfig, task Task, dir string) (string, error) {
	turns := c.MaxTurns
	if turns <= 0 {
		turns = task.MaxCalls
	}
	cmd := exec.CommandContext(ctx, c.Bin, "ask", "--dir", dir, "--max-turns", fmt.Sprint(turns), task.Goal)
	cmd.Dir = dir
	base := cfg.ProxyBaseURL
	if cfg.Anthropic {
		base += "#anthropic" // soma's native Messages adapter instead of the OpenAI-compatible one
	}
	cmd.Env = append(append(cleanEnv(), c.Env...), "SOMA_API_BASE="+base, "SOMA_MODEL="+cfg.Model, "SOMA_API_KEY=arena")
	if t := task.Tools; t != nil {
		// soma's sandbox sees only /usr by default; the task's tooling is mounted read-only.
		binds := append([]string(nil), t.ROPaths...)
		if t.PythonPath != "" {
			binds = append(binds, t.PythonPath+":"+somaToolsPythonPath)
			cmd.Env = append(cmd.Env, "SOMA_SANDBOX_ENV=PYTHONPATH="+somaToolsPythonPath)
		}
		cmd.Env = append(cmd.Env, "SOMA_SANDBOX_RO_BINDS="+strings.Join(binds, ","))
	}
	if task.HomeIsWorkspace {
		// Inside soma's sandbox the workspace is always mounted at /workspace.
		sandboxEnv := "HOME=/workspace"
		for i, kv := range cmd.Env {
			if rest, ok := strings.CutPrefix(kv, "SOMA_SANDBOX_ENV="); ok {
				sandboxEnv = rest + ";" + sandboxEnv
				cmd.Env = append(cmd.Env[:i], cmd.Env[i+1:]...)
				break
			}
		}
		cmd.Env = append(cmd.Env, "SOMA_SANDBOX_ENV="+sandboxEnv)
	}
	capMemory(cmd, cfg.MemoryMax)
	out, err := cmd.CombinedOutput()
	return string(out), err
}

// HermesContestant runs an installed Hermes Agent in one-shot mode with an isolated
// HERMES_HOME per run whose only provider is the metering proxy.
type HermesContestant struct {
	Bin string
	// BaseHome is an installed HERMES_HOME; its code is reused, its state is not.
	BaseHome string
	// ReasoningEffort, when set, is written to Hermes' agent.reasoning_effort; empty keeps
	// Hermes' own default.
	ReasoningEffort string
	// Uncontained runs Hermes directly on the host. By default it runs inside a mount namespace
	// (see containedCommand) because, with --yolo and its host terminal, Hermes has written task
	// output, settings files, pip packages and model downloads into the operator's real home.
	Uncontained bool
}

func (c HermesContestant) Name() string { return "hermes" }

func (c HermesContestant) Version() string {
	cmd := exec.Command(c.Bin, "--version")
	cmd.Env = append(cleanEnv(), "HERMES_HOME="+c.BaseHome)
	out, err := cmd.CombinedOutput()
	if err != nil {
		return "unknown"
	}
	return strings.TrimSpace(strings.SplitN(string(out), "\n", 2)[0])
}

func (c HermesContestant) config(cfg RunConfig, maxTurns int) string {
	// Same budget as soma: Hermes' turn limit equals the task's call budget (the proxy also
	// enforces it). Its default local terminal backend runs on the host.
	effortLine := ""
	if e := strings.TrimSpace(c.ReasoningEffort); e != "" {
		effortLine = fmt.Sprintf("  reasoning_effort: %q\n", e)
	}
	provider, base := "custom", cfg.ProxyBaseURL
	if cfg.Anthropic {
		// Hermes' native Anthropic provider (cache breakpoints, thinking handling). It accepts a
		// base URL override only when the path ends in /anthropic; the proxy strips that prefix.
		provider, base = "anthropic", strings.TrimSuffix(cfg.ProxyBaseURL, "/v1")+"/anthropic"
	}
	return fmt.Sprintf(`model:
  default: %q
  provider: %q
  base_url: %q
  api_key: "arena"
agent:
  max_turns: %d
%sterminal:
  backend: "local"
`, cfg.Model, provider, base, maxTurns, effortLine)
}

// hermesReady is printed by the supervisor script once Hermes' warm-up prompt has finished.
const hermesReady = "ARENA-HERMES-READY"

// Prepare gives the attempt its own fresh HERMES_HOME and lets Hermes finish its first-run setup
// in it (installing bundled tools, starting its gateway daemon: about 13 seconds) by answering one
// trivial prompt. The runner serves that prompt from the proxy's warm-up mode, so it costs nothing
// and is not timed. A fresh home per attempt keeps Hermes' memory and session history from
// carrying over between attempts; warming it keeps that isolation from being billed to Hermes as
// wall time, which an installed Hermes never pays.
//
// Warm-up and task run inside one process tree (and, contained, one namespace): a small shell
// script answers the warm-up prompt, prints hermesReady, waits for a line on stdin, then runs the
// task. That keeps the gateway Hermes started during warm-up alive for the timed run.
func (c HermesContestant) Prepare(ctx context.Context, cfg RunConfig, task Task, dir string) (func(context.Context, string) (string, error), func(), error) {
	home, err := os.MkdirTemp("", "arena-hermes-home-")
	if err != nil {
		return nil, nil, err
	}
	var cmd *exec.Cmd
	cleanup := func() {
		if cmd != nil && cmd.Process != nil {
			_ = cmd.Process.Kill()
			_ = cmd.Wait()
		}
		stopHermesGateway(home)
		_ = os.RemoveAll(home)
		if task.HomeIsWorkspace {
			removeMountpoints(dir, c.installRoots())
		}
	}
	if err := os.WriteFile(filepath.Join(home, "config.yaml"), []byte(c.config(cfg, task.MaxCalls)), 0o600); err != nil {
		cleanup()
		return nil, nil, err
	}
	cmd, err = c.command(home, dir, task.HomeIsWorkspace, "Reply with the single word: ok", task.Goal)
	if err != nil {
		cleanup()
		return nil, nil, err
	}
	if t := task.Tools; t != nil && t.PythonPath != "" {
		// Hermes sees the host's files (read-only), so the libraries only need to be importable.
		cmd.Env = append(cmd.Env, "PYTHONPATH="+t.PythonPath)
	}
	if cfg.Anthropic {
		// A placeholder: the proxy replaces it with the real key, which Hermes never sees.
		cmd.Env = append(cmd.Env, "ANTHROPIC_API_KEY=arena")
	}
	capMemory(cmd, cfg.MemoryMax)
	stdin, err := cmd.StdinPipe()
	if err != nil {
		cleanup()
		return nil, nil, err
	}
	pr, pw, err := os.Pipe()
	if err != nil {
		cleanup()
		return nil, nil, err
	}
	cmd.Stdout, cmd.Stderr = pw, pw
	if err := cmd.Start(); err != nil {
		_ = pr.Close()
		_ = pw.Close()
		cmd = nil
		cleanup()
		return nil, nil, err
	}
	_ = pw.Close()
	out := bufio.NewReader(pr)
	ready := make(chan error, 1)
	go func() {
		for {
			line, err := out.ReadString('\n')
			if strings.TrimSpace(line) == hermesReady {
				ready <- nil
				return
			}
			if err != nil {
				ready <- fmt.Errorf("hermes exited during warm-up: %w", err)
				return
			}
		}
	}()
	select {
	case err := <-ready:
		if err != nil {
			_ = pr.Close()
			cleanup()
			return nil, nil, err
		}
	case <-time.After(3 * time.Minute):
		_ = pr.Close()
		cleanup()
		return nil, nil, errors.New("hermes warm-up timed out")
	case <-ctx.Done():
		_ = pr.Close()
		cleanup()
		return nil, nil, ctx.Err()
	}

	run := func(ctx context.Context, _ string) (string, error) {
		defer func() { _ = pr.Close() }()
		stop := make(chan struct{})
		defer close(stop)
		go func() {
			select {
			case <-ctx.Done():
				_ = cmd.Process.Kill()
			case <-stop:
			}
		}()
		_, _ = io.WriteString(stdin, "go\n")
		_ = stdin.Close()
		body, _ := io.ReadAll(out)
		err := cmd.Wait()
		return string(body), err
	}
	return run, cleanup, nil
}

// Run prepares and runs one attempt (used when the caller does not prepare separately).
func (c HermesContestant) Run(ctx context.Context, cfg RunConfig, task Task, dir string) (string, error) {
	run, cleanup, err := c.Prepare(ctx, cfg, task, dir)
	if err != nil {
		return "", err
	}
	defer cleanup()
	return run(ctx, dir)
}

// installRoots are the directories of the Hermes installation; when they lie inside the
// operator's home they must stay visible after the home is hidden.
func (c HermesContestant) installRoots() []string {
	var roots []string
	add := func(p string) {
		if p == "" {
			return
		}
		if abs, err := filepath.Abs(p); err == nil {
			for _, r := range roots {
				if abs == r || strings.HasPrefix(abs, r+string(filepath.Separator)) {
					return
				}
			}
			roots = append(roots, abs)
		}
	}
	if c.BaseHome != "" {
		add(filepath.Dir(c.BaseHome))
	}
	add(filepath.Dir(c.Bin))
	return roots
}

// hermesSupervisor answers the warm-up prompt ($1), announces readiness, waits for one line on
// stdin, then becomes the task run ($2). $0 is the hermes launcher. --yolo because one-shot mode
// denies prompts that nobody can answer; Hermes' hardline blocklist still applies.
const hermesSupervisor = `"$0" -z "$1" --yolo >/dev/null 2>&1; echo ` + hermesReady + `; IFS= read -r _; exec "$0" -z "$2" --yolo`

// command builds the warm-up-then-task process for one attempt, with dir as working directory.
//
// Contained (the default), Hermes runs in its own mount namespace: the whole host is visible but
// read-only, the operator's home directory is hidden, and only dir, the attempt's HERMES_HOME
// and a private /tmp are writable. The network is shared, as Hermes needs the metering proxy
// and may use the internet like on a normal installation. With homeIsWorkspace, dir is mounted
// at the operator's home path, so however Hermes resolves "home" (environment or passwd) it
// lands in the workspace.
func (c HermesContestant) command(hermesHome, dir string, homeIsWorkspace bool, warmPrompt, prompt string) (*exec.Cmd, error) {
	script := []string{"-c", hermesSupervisor, c.Bin, warmPrompt, prompt}
	env := append(cleanEnv(), "HERMES_HOME="+hermesHome)
	if c.Uncontained {
		cmd := exec.Command("/bin/sh", script...)
		cmd.Dir = dir
		if homeIsWorkspace {
			env = append(env, "HOME="+dir)
		}
		cmd.Env = env
		return cmd, nil
	}
	bwrap, err := exec.LookPath("bwrap")
	if err != nil {
		return nil, errors.New("arena: bwrap is required to contain the hermes contestant (install bubblewrap, or pass --hermes-uncontained to run it directly on this machine)")
	}
	realHome, err := os.UserHomeDir()
	if err != nil {
		return nil, err
	}
	args := []string{
		"--ro-bind", "/", "/",
		"--dev", "/dev",
		"--proc", "/proc",
		"--tmpfs", "/tmp",
		// No access to the desktop session, D-Bus or other per-user sockets; DNS keeps working.
		"--tmpfs", "/run",
		"--ro-bind-try", "/run/systemd/resolve", "/run/systemd/resolve",
	}
	workdir := dir
	if homeIsWorkspace {
		args = append(args, "--bind", dir, realHome)
		workdir = realHome
	} else {
		args = append(args, "--tmpfs", realHome, "--bind", dir, dir)
	}
	for _, r := range c.installRoots() {
		args = append(args, "--ro-bind", r, r)
	}
	args = append(args,
		"--bind", hermesHome, hermesHome,
		"--chdir", workdir,
		"--unshare-pid", "--unshare-ipc", "--new-session", "--die-with-parent",
		"--setenv", "HOME", realHome,
	)
	// Session variables point at sockets that do not exist inside the namespace. They are removed
	// there, not from the command's own environment, which systemd-run may still need.
	for _, k := range []string{"DISPLAY", "WAYLAND_DISPLAY", "XAUTHORITY", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "SSH_AUTH_SOCK"} {
		args = append(args, "--unsetenv", k)
	}
	args = append(args, "--", "/bin/sh")
	cmd := exec.Command(bwrap, append(args, script...)...)
	cmd.Env = env
	return cmd, nil
}

// removeMountpoints deletes the empty directories bwrap created inside dir as mount points for
// paths under the operator's home (dir was mounted there). Only empty directories are removed.
func removeMountpoints(dir string, roots []string) {
	realHome, err := os.UserHomeDir()
	if err != nil {
		return
	}
	for _, r := range roots {
		rel, err := filepath.Rel(realHome, r)
		if err != nil || strings.HasPrefix(rel, "..") {
			continue
		}
		for p := filepath.Join(dir, rel); p != dir && strings.HasPrefix(p, dir); p = filepath.Dir(p) {
			if os.Remove(p) != nil { // not empty, or already gone: stop climbing
				break
			}
		}
	}
}

// stopHermesGateway stops the gateway daemon Hermes started for this home, so attempts do not
// leave daemons behind.
func stopHermesGateway(home string) {
	raw, err := os.ReadFile(filepath.Join(home, "gateway.pid"))
	if err != nil {
		return
	}
	var info struct {
		PID   int    `json:"pid"`
		Home  string `json:"hermes_home"`
		PIDNS string `json:"pidns"`
	}
	if json.Unmarshal(raw, &info) != nil || info.PID <= 1 || info.Home != home {
		return
	}
	// A contained Hermes has its own pid namespace: the recorded pid means nothing out here (it
	// could be any host process), and that gateway already died with the namespace.
	if own, err := os.Readlink("/proc/self/ns/pid"); err != nil || !strings.Contains(own, "["+info.PIDNS+"]") {
		return
	}
	proc, err := os.FindProcess(info.PID)
	if err != nil || proc.Signal(syscall.SIGTERM) != nil {
		return
	}
	// Give it a moment to exit, so it does not write into the home while it is being removed.
	for i := 0; i < 30 && proc.Signal(syscall.Signal(0)) == nil; i++ {
		time.Sleep(100 * time.Millisecond)
	}
}

// cleanEnv passes the environment without any provider credentials, so a contestant can only
// reach the model through the metering proxy.
func cleanEnv() []string {
	var out []string
	for _, kv := range os.Environ() {
		k, _, _ := strings.Cut(kv, "=")
		u := strings.ToUpper(k)
		if strings.Contains(u, "KEY") || strings.Contains(u, "TOKEN") || strings.Contains(u, "SECRET") ||
			strings.HasPrefix(u, "SOMA_") || strings.HasPrefix(u, "HERMES_") || strings.HasPrefix(u, "OPENAI_") || strings.HasPrefix(u, "ANTHROPIC_") {
			continue
		}
		out = append(out, kv)
	}
	return out
}

// Result is one measured contestant attempt at one task.
type Result struct {
	Task       string  `json:"task"`
	Category   string  `json:"category,omitempty"`
	Contestant string  `json:"contestant"`
	Repeat     int     `json:"repeat"`
	Passed     bool    `json:"passed"`
	GraderOut  string  `json:"grader_output"`
	Usage      Usage   `json:"usage"`
	WallSec    float64 `json:"wall_seconds"`
	ExitError  string  `json:"exit_error,omitempty"`
	TimedOut   bool    `json:"timed_out,omitempty"`
	// Void: the contestant never made a model call, even after retries (it could not start).
	// Void attempts are reported but not counted as passes or failures.
	Void bool `json:"void,omitempty"`
	// StartupRetries is how many times the attempt was made again because the contestant had
	// not reached the model.
	StartupRetries int `json:"startup_retries,omitempty"`
}

// Runner executes a task set for every contestant.
type Runner struct {
	Proxy       *Proxy
	Config      RunConfig
	Contestants []Contestant
	Tasks       []Task
	Repeats     int
	// Jobs is how many attempts run at the same time (default 1). Each has its own proxy address,
	// so metering stays per attempt; wall times then include contention between attempts.
	Jobs int
	// Log receives progress lines.
	Log func(string)
	// KeepDir, when set, preserves every attempt's workspace and outputs under it.
	KeepDir string
	// OnResult, when set, is called with each attempt's result as soon as it is graded (from
	// several goroutines when Jobs > 1, one call at a time).
	OnResult func(Result)
	// Done holds results of attempts made earlier (an interrupted run being resumed). Those
	// attempts are not made again; their results are returned with the new ones.
	Done []Result
}

type plannedAttempt struct {
	c    Contestant
	task Task
	rep  int
}

// plan lists every attempt in the order a sequential run makes them.
func (r *Runner) plan() []plannedAttempt {
	repeats := r.Repeats
	if repeats <= 0 {
		repeats = 1
	}
	var out []plannedAttempt
	for rep := 1; rep <= repeats; rep++ {
		for _, task := range r.Tasks {
			// Alternate contestant order per repeat so neither always runs first.
			order := append([]Contestant(nil), r.Contestants...)
			if rep%2 == 0 {
				for i, j := 0, len(order)-1; i < j; i, j = i+1, j-1 {
					order[i], order[j] = order[j], order[i]
				}
			}
			for _, c := range order {
				out = append(out, plannedAttempt{c, task, rep})
			}
		}
	}
	return out
}

// Run executes all attempts, Jobs at a time, and stops early when the proxy's spend cap is
// reached. Results come back in plan order whatever order the attempts finished in.
func (r *Runner) Run(ctx context.Context) ([]Result, error) {
	plan := r.plan()
	jobs := r.Jobs
	if jobs < 1 {
		jobs = 1
	}
	if jobs > len(plan) {
		jobs = len(plan)
	}
	lanes := []*Proxy{r.Proxy}
	for len(lanes) < jobs {
		f, err := r.Proxy.Fork()
		if err != nil {
			return nil, err
		}
		lanes = append(lanes, f)
	}
	ctx, cancel := context.WithCancel(ctx)
	defer cancel()
	var (
		mu       sync.Mutex
		next     int
		done     = make([]*Result, len(plan))
		firstErr error
		wg       sync.WaitGroup
	)
	// Attempts already made by the run being resumed keep their results and are skipped.
	prior := map[string]*Result{}
	for i := range r.Done {
		d := &r.Done[i]
		prior[fmt.Sprintf("%s/%s/%d", d.Contestant, d.Task, d.Repeat)] = d
	}
	skip := make([]bool, len(plan))
	for i, a := range plan {
		if d := prior[fmt.Sprintf("%s/%s/%d", a.c.Name(), a.task.ID, a.rep)]; d != nil {
			done[i], skip[i] = d, true
		}
	}
	for _, lane := range lanes {
		wg.Add(1)
		go func(lane *Proxy) {
			defer wg.Done()
			for {
				mu.Lock()
				for next < len(plan) && skip[next] {
					next++
				}
				if firstErr != nil || next >= len(plan) {
					mu.Unlock()
					return
				}
				if r.Proxy.CapReached() {
					firstErr = fmt.Errorf("spend cap $%.2f reached", r.Proxy.capUSD)
					mu.Unlock()
					return
				}
				i := next
				next++
				mu.Unlock()
				a := plan[i]
				res, err := r.attempt(ctx, lane, a.c, a.task, a.rep)
				mu.Lock()
				if err != nil {
					if firstErr == nil {
						firstErr = err
						cancel()
					}
					mu.Unlock()
					return
				}
				done[i] = &res
				if r.OnResult != nil {
					r.OnResult(res)
				}
				mu.Unlock()
				if r.Log != nil {
					r.Log(fmt.Sprintf("%s/%s #%d pass=%v calls=%d tokens=%d cost=$%.4f wall=%.0fs spent=$%.2f",
						res.Contestant, res.Task, a.rep, res.Passed, res.Usage.Calls, res.Usage.InputTokens+res.Usage.OutputTokens, res.Usage.CostUSD, res.WallSec, r.Proxy.SpentUSD()))
				}
			}
		}(lane)
	}
	wg.Wait()
	var results []Result
	for _, d := range done {
		if d != nil {
			results = append(results, *d)
		}
	}
	if firstErr != nil {
		return results, fmt.Errorf("%w after %d attempts", firstErr, len(results))
	}
	return results, nil
}

// startupRetryWaits are the pauses before each retry of an attempt in which the contestant never
// reached the model. Start-up failures have come in bursts lasting minutes (a dependency fetch
// timing out), so the waits grow.
var startupRetryWaits = []time.Duration{30 * time.Second, 2 * time.Minute, 5 * time.Minute}

// attempt runs one contestant on one task, metered through lane.
//
// An attempt in which the contestant made no model call at all did not test the contestant: it
// failed to start (Hermes' per-attempt home could not fetch its dependencies, its gateway did not
// come up). The same rule covers every contestant: such an attempt is made again, in a fresh
// workspace, after a pause; if the contestant still has not reached the model after the last
// retry, the attempt is recorded as void and left out of the pass rates.
func (r *Runner) attempt(ctx context.Context, lane *Proxy, c Contestant, task Task, rep int) (Result, error) {
	for try := 0; ; try++ {
		res, err := r.attemptOnce(ctx, lane, c, task, rep)
		var prepErr *prepareError
		switch {
		case errors.As(err, &prepErr):
			// The contestant could not be started at all: same treatment as a zero-call attempt.
			res = Result{Task: task.ID, Category: task.Category, Contestant: c.Name(), Repeat: rep, ExitError: err.Error()}
		case err != nil:
			return res, err
		}
		reached := res.Usage.Calls > 0 || res.Usage.Refused > 0
		res.StartupRetries = try
		if reached || ctx.Err() != nil || r.Proxy.CapReached() {
			return res, nil
		}
		if try >= len(startupRetryWaits) {
			res.Void, res.Passed = true, false
			return res, nil
		}
		if r.Log != nil {
			r.Log(fmt.Sprintf("%s/%s #%d made no model call (%s); retrying in %s", c.Name(), task.ID, rep, firstLine(res.ExitError), startupRetryWaits[try]))
		}
		select {
		case <-time.After(startupRetryWaits[try]):
		case <-ctx.Done():
			return res, nil
		}
	}
}

// prepareError marks a failure of a contestant's untimed setup.
type prepareError struct{ err error }

func (e *prepareError) Error() string { return e.err.Error() }
func (e *prepareError) Unwrap() error { return e.err }

func firstLine(s string) string {
	s = strings.TrimSpace(s)
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		s = s[:i]
	}
	if s == "" {
		return "exited normally"
	}
	if len(s) > 80 {
		s = s[:80]
	}
	return s
}

func (r *Runner) attemptOnce(ctx context.Context, lane *Proxy, c Contestant, task Task, rep int) (Result, error) {
	dir, err := os.MkdirTemp("", "arena-"+task.ID+"-")
	if err != nil {
		return Result{}, err
	}
	defer func() { _ = os.RemoveAll(dir) }()
	if err := task.Seed(dir); err != nil {
		return Result{}, fmt.Errorf("seed %s: %w", task.ID, err)
	}
	return r.attemptIn(ctx, lane, c, task, rep, dir, filepath.Join(task.ID, fmt.Sprintf("%s-%d", c.Name(), rep)))
}

// attemptIn runs one metered, timed and graded attempt in dir, which the caller has seeded.
// keepAs is where the attempt is preserved under KeepDir.
func (r *Runner) attemptIn(ctx context.Context, lane *Proxy, c Contestant, task Task, rep int, dir, keepAs string) (Result, error) {
	cfg := r.Config
	cfg.ProxyBaseURL = lane.BaseURL()
	run := func(ctx context.Context, dir string) (string, error) { return c.Run(ctx, cfg, task, dir) }
	if p, ok := c.(preparer); ok {
		lane.BeginWarmup()
		prepared, cleanup, err := p.Prepare(ctx, cfg, task, dir)
		if err != nil {
			if ctx.Err() != nil {
				return Result{}, ctx.Err()
			}
			return Result{}, &prepareError{fmt.Errorf("prepare %s: %w", c.Name(), err)}
		}
		defer cleanup()
		run = prepared
	}
	session := fmt.Sprintf("%s/%s/%d", c.Name(), task.ID, rep)
	lane.Begin(session, task.MaxCalls)
	wall := r.Config.WallClock
	if wall <= 0 {
		wall = 20 * time.Minute
	}
	runCtx, cancel := context.WithTimeout(ctx, wall)
	start := time.Now()
	agentOut, runErr := run(runCtx, dir)
	cancel()
	res := Result{Task: task.ID, Category: task.Category, Contestant: c.Name(), Repeat: rep, WallSec: time.Since(start).Seconds(), Usage: lane.End(session)}
	calls := lane.Calls(session)
	if errors.Is(runCtx.Err(), context.DeadlineExceeded) {
		res.TimedOut = true
	}
	if runErr != nil {
		res.ExitError = runErr.Error()
	}
	res.Passed, res.GraderOut = grade(ctx, task, dir)
	if r.KeepDir != "" {
		keepAttempt(filepath.Join(r.KeepDir, keepAs), dir, agentOut, res.GraderOut, calls)
	}
	return res, nil
}

// keepAttempt preserves an attempt's final workspace (including any agent state such as .soma)
// plus the agent's output, the grader's verdict and a per-call summary, for failure analysis.
func keepAttempt(dest, dir, agentOut, graderOut string, calls []CallRecord) {
	if err := os.MkdirAll(dest, 0o755); err != nil {
		return
	}
	_ = exec.Command("cp", "-a", dir+"/.", filepath.Join(dest, "workspace")).Run()
	_ = os.WriteFile(filepath.Join(dest, "agent-output.txt"), []byte(agentOut), 0o644)
	_ = os.WriteFile(filepath.Join(dest, "grader-output.txt"), []byte(graderOut), 0o644)
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	for _, c := range calls {
		_ = enc.Encode(c)
	}
	_ = os.WriteFile(filepath.Join(dest, "calls.jsonl"), buf.Bytes(), 0o644)
}

// grade runs the held-out grader from outside the workspace.
func grade(ctx context.Context, task Task, dir string) (bool, string) {
	if task.GradeFunc != nil {
		return task.GradeFunc(ctx, dir)
	}
	f, err := os.CreateTemp("", "arena-grader-*.py")
	if err != nil {
		return false, err.Error()
	}
	defer func() { _ = os.Remove(f.Name()) }()
	_, _ = f.WriteString(task.Grader)
	_ = f.Close()
	gctx, cancel := context.WithTimeout(ctx, 2*time.Minute)
	defer cancel()
	// A private bytecode cache: never trust __pycache__ left in the workspace (stale .pyc files
	// can survive same-size edits made within the same second).
	cache, err := os.MkdirTemp("", "arena-pycache-")
	if err != nil {
		return false, err.Error()
	}
	defer func() { _ = os.RemoveAll(cache) }()
	cmd := exec.CommandContext(gctx, "python3", f.Name(), dir)
	cmd.Env = append(os.Environ(), "PYTHONPYCACHEPREFIX="+cache)
	out, err := cmd.CombinedOutput()
	text := strings.TrimSpace(string(out))
	if len(text) > 2000 {
		text = text[len(text)-2000:]
	}
	return err == nil && strings.HasSuffix(text, "PASS"), text
}

package dag

import "fmt"

// splitAdviceFor is how to redo a tool call that was too large for one response. Parts go in
// separate turns: the output limit applies to a whole response, so several large calls in one
// turn hit it too. Reasoning counts against the same limit, hence the last sentence.
func splitAdviceFor(tool string) string {
	const brief = " Keep reasoning brief: it counts against the same output limit."
	switch tool {
	case "fs_patch":
		return "Split the change into several smaller fs_patch calls, one or two per turn. Do not replace the existing file with a partial version." + brief
	case "exec", "bg_exec", "execute_code":
		return "Put the long script in a file, written in parts over several turns (fs_write the first part, then fs_write with append=true for each further part, one part per turn), then run it with a short command." + brief
	default:
		return "Write the content in parts over several turns: the first part (at most about 300 lines) with fs_write, " +
			"then each further part with fs_write and append=true, one part per turn. If you were changing an existing file, use several small fs_patch calls instead of rewriting it." + brief
	}
}

// truncationNotice tells the model that its previous response was discarded at the output limit,
// and what to do differently.
func truncationNotice(t *OutputTruncatedError) string {
	if t.PartialTool == "" {
		return fmt.Sprintf("[soma] Your previous response hit the %d-token output limit before producing any text or tool call, so it was discarded. "+
			"Respond now with a single concrete tool call. Keep reasoning brief, and write large files in parts (fs_write the first part, then fs_write with append=true for each further part) instead of one huge call.", t.MaxTokens)
	}
	return fmt.Sprintf("[soma] Your %s call was cut off by the %d-token output limit after %d bytes of arguments, so it was NOT executed. "+
		"Do not send the same call again: it would be cut off at the same point. %s", t.PartialTool, t.MaxTokens, t.PartialArgBytes, splitAdviceFor(t.PartialTool))
}

// droppedCallNotice covers the case where earlier calls of a response were complete and ran, and
// only the last one was cut off.
func droppedCallNotice(tool string) string {
	return fmt.Sprintf("[soma] The last tool call of your previous response (%s) was cut off by the output limit and was NOT executed; the calls before it ran. "+
		"Do not send the same call again unchanged. %s", tool, splitAdviceFor(tool))
}

package pipeline

import (
	"fmt"

	"etl/sink"
	"etl/source"
	"etl/stage"
)

// Job is one named pipeline to run.
type Job struct {
	Name   string
	Source source.Source
	Stages []stage.Stage
	Sink   sink.Sink
}

// RunAll runs the jobs one after another and stops at the first job whose Run returns an error.
// It returns the reports of every job that was started, including the one that failed.
func RunAll(jobs []Job) ([]Report, error) {
	var reports []Report
	for _, j := range jobs {
		rep, err := Run(j.Source, j.Stages, j.Sink)
		reports = append(reports, rep)
		if err != nil {
			return reports, fmt.Errorf("job %s: %w", j.Name, err)
		}
	}
	return reports, nil
}

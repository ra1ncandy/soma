// Revenue report: prices the orders from a price history and totals them per region.
//
//	go build -o report . && ./report prices.csv orders.csv regions.csv
package main

import (
	"encoding/csv"
	"fmt"
	"os"
	"sort"
	"strconv"
)

type price struct {
	sku   string
	eff   int64
	cents int64
}

type region struct {
	name string
	bp   int64
}

type agg struct {
	name                       string
	orders, units, revenue, tx int64
}

func readCSV(path string) [][]string {
	f, err := os.Open(path)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	defer f.Close()
	r := csv.NewReader(f)
	r.FieldsPerRecord = -1
	rows, err := r.ReadAll()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if len(rows) > 0 {
		rows = rows[1:] // header
	}
	return rows
}

func must(s string) int64 {
	v, err := strconv.ParseInt(s, 10, 64)
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	return v
}

func main() {
	if len(os.Args) != 4 {
		fmt.Fprintln(os.Stderr, "usage: report prices.csv orders.csv regions.csv")
		os.Exit(2)
	}
	var prices []price
	for _, r := range readCSV(os.Args[1]) {
		prices = append(prices, price{r[0], must(r[1]), must(r[2])})
	}
	var regions []region
	for _, r := range readCSV(os.Args[3]) {
		regions = append(regions, region{r[0], must(r[1])})
	}

	var aggs []*agg
	unpriced := 0
	for _, o := range readCSV(os.Args[2]) {
		sku, ts, qty, reg := o[1], must(o[2]), must(o[3]), o[4]

		// The price in force: the latest row for the sku that is effective at or before ts; of rows
		// with the same effective time the one later in the file wins.
		found := false
		var bestEff, bestCents int64
		for _, p := range prices {
			if p.sku == sku && p.eff <= ts && (!found || p.eff >= bestEff) {
				found, bestEff, bestCents = true, p.eff, p.cents
			}
		}
		if !found {
			unpriced++
			continue
		}

		var bp int64
		for _, rg := range regions {
			if rg.name == reg {
				bp = rg.bp
				break
			}
		}
		revenue := qty * bestCents
		tax := revenue * bp / 10000 // Go integer division: truncates toward zero, per order

		var a *agg
		for _, x := range aggs {
			if x.name == reg {
				a = x
				break
			}
		}
		if a == nil {
			a = &agg{name: reg}
			aggs = append(aggs, a)
		}
		a.orders++
		a.units += qty
		a.revenue += revenue
		a.tx += tax
	}

	sort.Slice(aggs, func(i, j int) bool { return aggs[i].name < aggs[j].name })
	w := csv.NewWriter(os.Stdout)
	w.Write([]string{"region", "orders", "units", "revenue_cents", "tax_cents"})
	for _, a := range aggs {
		w.Write([]string{a.name, strconv.FormatInt(a.orders, 10), strconv.FormatInt(a.units, 10),
			strconv.FormatInt(a.revenue, 10), strconv.FormatInt(a.tx, 10)})
	}
	w.Write([]string{"unpriced", strconv.Itoa(unpriced)})
	w.Flush()
	if err := w.Error(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}

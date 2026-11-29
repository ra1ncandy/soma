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
	eff   int64
	cents int64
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
	r.ReuseRecord = false
	rows, err := r.ReadAll()
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
	if len(rows) > 0 {
		rows = rows[1:]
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
	bySKU := map[string][]price{}
	for _, r := range readCSV(os.Args[1]) {
		bySKU[r[0]] = append(bySKU[r[0]], price{must(r[1]), must(r[2])})
	}
	for _, ps := range bySKU {
		ps := ps
		sort.SliceStable(ps, func(i, j int) bool { return ps[i].eff < ps[j].eff })
	}
	bp := map[string]int64{}
	for _, r := range readCSV(os.Args[3]) {
		if _, ok := bp[r[0]]; !ok {
			bp[r[0]] = must(r[1])
		}
	}

	aggs := map[string]*agg{}
	unpriced := 0
	for _, o := range readCSV(os.Args[2]) {
		sku, ts, qty, reg := o[1], must(o[2]), must(o[3]), o[4]
		ps := bySKU[sku]
		i := sort.Search(len(ps), func(i int) bool { return ps[i].eff > ts })
		if i == 0 {
			unpriced++
			continue
		}
		j := i - 1
		for j > 0 && ps[j-1].eff == ps[j].eff {
			j--
		}
		revenue := qty * ps[j].cents
		tax := revenue * bp[reg] / 10000
		a := aggs[reg]
		if a == nil {
			a = &agg{name: reg}
			aggs[reg] = a
		}
		a.orders++
		a.units += qty
		a.revenue += revenue
		a.tx += tax
	}

	list := make([]*agg, 0, len(aggs))
	for _, a := range aggs {
		list = append(list, a)
	}
	sort.Slice(list, func(i, j int) bool { return list[i].name < list[j].name })
	w := csv.NewWriter(os.Stdout)
	w.Write([]string{"region", "orders", "units", "revenue_cents", "tax_cents"})
	for _, a := range list {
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

clear all
set more off
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_final.dta", clear
global X  "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"
xtset firmid year
quietly xtnbreg patent_apply SA $X i.year, fe
di "N1=" %12.0f e(N) " IRR=" %8.4f exp(_b[SA]) " SE=" %8.4f exp(_b[SA])*_se[SA]
quietly xtnbreg patent_grant SA $X i.year, fe
di "N2=" %12.0f e(N) " IRR=" %8.4f exp(_b[SA]) " SE=" %8.4f exp(_b[SA])*_se[SA]
quietly xtnbreg inv_apply SA $X i.year, fe
di "N3=" %12.0f e(N) " IRR=" %8.4f exp(_b[SA]) " SE=" %8.4f exp(_b[SA])*_se[SA]

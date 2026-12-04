clear all
set more off
set linesize 220
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
global tab "C:/Users/32639/WorkBuddy/金融大数据/output/tabs"
use "$out/_final.dta", clear
global XN "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ INST Mshare"
gen byte anypat = (patent_apply>0) if !missing(patent_apply)
gen byte anygrt = (patent_grant>0) if !missing(patent_grant)

eststo clear
eststo g1: quietly reghdfe anypat SA_res $XN, absorb(firmid year) vce(cluster firmid)
eststo g2: quietly reghdfe anygrt SA_res $XN, absorb(firmid year) vce(cluster firmid)
eststo g3: quietly reghdfe lpat   SA_res $XN if patent_apply>0, absorb(firmid year) vce(cluster firmid)
eststo g4: quietly reghdfe lgrant SA_res $XN if patent_grant>0, absorb(firmid year) vce(cluster firmid)
esttab g1 g2 g3 g4 using "$tab/t7.csv", replace ///
    keep(SA_res) b(%9.4f) se(%9.4f) star(* 0.10 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.4f)) nogaps plain
di "OK"

*==============================================================
* 06_pairs.do  候选「解释变量—被解释变量」组合的显著性与方向筛查
*==============================================================
clear all
set more off
set linesize 200
global raw "D:/金融大数据"
global out "C:/Users/32639/WorkBuddy/金融大数据/output"

use "$out/_base.dta", clear
merge 1:1 stkcd year using "$out/_fc.dta",   keep(master match) nogen
merge 1:1 stkcd year using "$out/_pat.dta",  keep(master match) nogen
merge 1:1 stkcd year using "$out/_gws.dta",  keep(master match) nogen
merge 1:1 stkcd year using "$out/_co2.dta",  keep(master match) nogen
keep if inrange(year,2011,2024)

gen SA  = abs(SA_raw)
gen lpat = ln(1+patent_apply)
gen linv = ln(1+inv_apply)
gen lnSize = Size
gen lnBoard = ln(Board)
gen lnAge  = ln(1+ListAge)
egen firmid = group(stkcd)
egen cityid = group(所属城市)
egen indid  = group(Industry)
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge"

*---- 描述 ----
sum SA KZ FC WW lpat linv gws co2int co2 TobinQ ROA INST Mshare Size Lev, sep(0)

*---- 组合筛查：连续型解释变量 ----
di "@@@@@ 1. 融资约束 -> 创新 @@@@@"
foreach x in SA KZ FC {
    quietly reghdfe lpat `x' $X, absorb(firmid year) vce(cluster firmid)
    di "`x' -> lpat  b=" %8.4f _b[`x'] " se=" %8.4f _se[`x'] " p=" %6.4f 2*ttail(e(df_r),abs(_b[`x']/_se[`x'])) " N=" e(N)
    quietly reghdfe linv `x' $X, absorb(firmid year) vce(cluster firmid)
    di "`x' -> linv  b=" %8.4f _b[`x'] " se=" %8.4f _se[`x'] " p=" %6.4f 2*ttail(e(df_r),abs(_b[`x']/_se[`x'])) " N=" e(N)
}

di "@@@@@ 2. 机构投资者 -> 漂绿/ESG @@@@@"
quietly reghdfe gws INST $X, absorb(firmid year) vce(cluster firmid)
di "INST -> gws  b=" %8.4f _b[INST] " se=" %8.4f _se[INST] " p=" %6.4f 2*ttail(e(df_r),abs(_b[INST]/_se[INST])) " N=" e(N)
quietly reghdfe gws Top1 $X, absorb(firmid year) vce(cluster firmid)
di "Top1 -> gws  b=" %8.4f _b[Top1] " se=" %8.4f _se[Top1] " p=" %6.4f 2*ttail(e(df_r),abs(_b[Top1]/_se[Top1])) " N=" e(N)

di "@@@@@ 3. 碳排放 -> 企业价值/绩效 @@@@@"
foreach y in TobinQ ROA ROE {
    quietly reghdfe `y' co2int $X if has_co2==1, absorb(firmid year) vce(cluster firmid)
    di "co2int -> `y'  b=" %8.4f _b[co2int] " se=" %8.4f _se[co2int] " p=" %6.4f 2*ttail(e(df_r),abs(_b[co2int]/_se[co2int])) " N=" e(N)
}

di "@@@@@ 4. 融资约束 -> 漂绿 @@@@@"
quietly reghdfe gws SA Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ, absorb(firmid year) vce(cluster firmid)
di "SA -> gws  b=" %8.4f _b[SA] " se=" %8.4f _se[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

di "@@@@@ 5. 数字/治理 -> 融资约束 @@@@@"
foreach x in INST Mshare Top1 Balance1 Dual Indep {
    quietly reghdfe SA `x' $X, absorb(firmid year) vce(cluster firmid)
    di "`x' -> SA  b=" %8.4f _b[`x'] " se=" %8.4f _se[`x'] " p=" %6.4f 2*ttail(e(df_r),abs(_b[`x']/_se[`x'])) " N=" e(N)
}
save "$out/_ana.dta", replace

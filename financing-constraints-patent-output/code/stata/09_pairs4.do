clear all
set more off
set linesize 200
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear
drop gws
merge 1:1 stkcd year using "$out/_gws2.dta", keep(master match) nogen
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"
foreach y in co2int lnco2i lnco2int {
  capture confirm variable `y'
  if !_rc {
    quietly reghdfe `y' huazhenge $X if has_co2==1, absorb(firmid year) vce(cluster firmid)
    di "ESG->`y'  b=" %12.5f _b[huazhenge] " p=" %6.4f 2*ttail(e(df_r),abs(_b[huazhenge]/_se[huazhenge])) " N=" e(N)
  }
}
quietly reghdfe co2int gws $X if has_co2==1, absorb(firmid year) vce(cluster firmid)
di "gws->co2int b=" %12.5f _b[gws] " p=" %6.4f 2*ttail(e(df_r),abs(_b[gws]/_se[gws])) " N=" e(N)
* 碳排放强度 -> 融资约束（城市聚类）
quietly reghdfe SA lnco2i Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ if has_co2==1, absorb(firmid year) vce(cluster cityid)
di "co2->SA(city) b=" %10.4f _b[lnco2i] " p=" %6.4f 2*ttail(e(df_r),abs(_b[lnco2i]/_se[lnco2i])) " N=" e(N)

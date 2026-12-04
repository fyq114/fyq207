clear all
set more off
set linesize 200
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear
drop gws
merge 1:1 stkcd year using "$out/_gws2.dta", keep(master match) nogen
gen lnco2i = ln(1+co2int)
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

sum huazhenge, detail
sum co2int, detail

foreach y in lpat linv patent_grant {
  capture confirm variable `y'
  if !_rc {
    quietly reghdfe `y' co2int $X if has_co2==1, absorb(firmid year) vce(cluster firmid)
    di "co2int->`y' b=" %10.4f _b[co2int] " p=" %6.4f 2*ttail(e(df_r),abs(_b[co2int]/_se[co2int])) " N=" e(N)
  }
}
foreach y in TobinQ ROA {
    quietly reghdfe `y' huazhenge $X, absorb(firmid year) vce(cluster firmid)
    di "ESG->`y' b=" %10.5f _b[huazhenge] " p=" %6.4f 2*ttail(e(df_r),abs(_b[huazhenge]/_se[huazhenge])) " N=" e(N)
}
quietly reghdfe lpat gws $X, absorb(firmid year) vce(cluster firmid)
di "gws->lpat b=" %10.4f _b[gws] " p=" %6.4f 2*ttail(e(df_r),abs(_b[gws]/_se[gws])) " N=" e(N)

* 融资约束->创新 的稳健版：不含规模/年龄控制，看系数是否稳定
global XS "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ"
quietly reghdfe lpat SA $XS, absorb(firmid year) vce(cluster firmid)
di "SA->lpat(无Size/Age) b=" %10.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
quietly reghdfe lpat KZ $X, absorb(firmid year) vce(cluster firmid)
di "KZ->lpat b=" %10.4f _b[KZ] " p=" %6.4f 2*ttail(e(df_r),abs(_b[KZ]/_se[KZ])) " N=" e(N)

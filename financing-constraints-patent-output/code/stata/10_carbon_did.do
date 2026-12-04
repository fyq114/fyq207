clear all
set more off
set linesize 200
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear
gen byte pilot = inlist(所属城市,"北京市","天津市","上海市","重庆市","广州市","深圳市","武汉市")
gen byte post13 = (year>=2013)
gen DIDc = pilot*post13
replace DIDc = 0 if missing(所属城市)
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"
tab DIDc
foreach y in lpat linv patent_grant lninv {
  capture confirm variable `y'
  if !_rc {
    quietly reghdfe `y' DIDc $X, absorb(firmid year) vce(cluster firmid)
    di "DIDc->`y' b=" %10.4f _b[DIDc] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DIDc]/_se[DIDc])) " N=" e(N)
  }
}
* 2010-2022 子样本
foreach y in lpat linv {
    quietly reghdfe `y' DIDc $X if inrange(year,2010,2022), absorb(firmid year) vce(cluster firmid)
    di "2010-22 DIDc->`y' b=" %10.4f _b[DIDc] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DIDc]/_se[DIDc])) " N=" e(N)
}
* 平行趋势：事件研究
gen ev = year - 2013 if pilot==1
forvalues k=4(-1)1 {
    gen d_`k' = (ev==-`k')
}
forvalues k=0/8 {
    gen d`k' = (ev==`k')
}
reghdfe linv d_4 d_3 d_2 d0 d1 d2 d3 d4 d5 d6 d7 d8 $X, absorb(firmid year) vce(cluster firmid)

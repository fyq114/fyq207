clear all
set more off
set linesize 200
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear

gen lgrant   = ln(1+patent_grant)
gen inv_share = inv_apply/patent_apply if patent_apply>0
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

di "@@@ 1 数量：ln专利总量 @@@"
quietly reghdfe lpat SA $X, absorb(firmid year) vce(cluster firmid)
di "lpat  b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
di "@@@ 2 质量：ln发明专利 @@@"
quietly reghdfe linv SA $X, absorb(firmid year) vce(cluster firmid)
di "linv  b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
di "@@@ 3 质量结构：发明专利占比 @@@"
quietly reghdfe inv_share SA $X if patent_apply>0, absorb(firmid year) vce(cluster firmid)
di "invshare b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
di "@@@ 4 授权端：ln授权总量 @@@"
quietly reghdfe lgrant SA $X, absorb(firmid year) vce(cluster firmid)
di "lgrant b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
di "@@@ 5 异质性：国企 vs 非国企 @@@"
foreach g in 0 1 {
  quietly reghdfe lpat SA $X if SOE==`g', absorb(firmid year) vce(cluster firmid)
  di "SOE=`g' b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
}
di "@@@ 6 交互：SA x SOE @@@"
gen SA_SOE = SA*SOE
quietly reghdfe lpat SA SA_SOE $X, absorb(firmid year) vce(cluster firmid)
di "SA b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA]))
di "SAxSOE b=" %8.4f _b[SA_SOE] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA_SOE]/_se[SA_SOE]))
di "@@@ 7 滞后一期 @@"
xtset firmid year
quietly reghdfe lpat L.SA $X, absorb(firmid year) vce(cluster firmid)
di "L.SA b=" %8.4f _b[L.SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[L.SA]/_se[L.SA])) " N=" e(N)
di "@@@ 8 专利为0的比例 @@@"
count if patent_apply==0
di "零专利占比=" %6.3f r(N)/_N

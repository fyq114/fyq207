clear all
set more off
set linesize 220
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear

gen lgrant = ln(1+patent_grant)
bysort stkcd: egen fa_m = mean(FIXED)
bysort indid: egen collat = median(fa_m)

global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

di "@@@ 1 交互：SA x 企业自身固定资产占比 @@@"
gen SA_FA = SA*FIXED
quietly reghdfe lpat SA SA_FA FIXED $X, absorb(firmid year) vce(cluster firmid)
di "SA     b=" %9.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA]))
di "SAxFA  b=" %9.4f _b[SA_FA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA_FA]/_se[SA_FA])) " N=" e(N)

di "@@@ 2 交互：SA x 行业可抵押性 @@@"
gen SA_col = SA*collat
quietly reghdfe lpat SA SA_col collat $X, absorb(firmid year) vce(cluster firmid)
di "SAcol  b=" %9.4f _b[SA_col] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA_col]/_se[SA_col])) " N=" e(N)

di "@@@ 3 交互：SA x 国企 @@@"
gen SA_SOE = SA*SOE
quietly reghdfe lpat SA SA_SOE $X, absorb(firmid year) vce(cluster firmid)
di "SASOE  b=" %9.4f _b[SA_SOE] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA_SOE]/_se[SA_SOE])) " N=" e(N)

di "@@@ 4 交互：SA x 东部 @@@"
gen byte east = (企业区域==2)
gen SA_east = SA*east
quietly reghdfe lpat SA SA_east $X, absorb(firmid year) vce(cluster firmid)
di "SAeast b=" %9.4f _b[SA_east] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA_east]/_se[SA_east])) " N=" e(N)

di "@@@ 5 交互：SA x 大企业 @@@"
egen sz_med = median(lnSize), by(year)
gen byte big = (lnSize>=sz_med) if !missing(lnSize)
gen SA_big = SA*big
quietly reghdfe lpat SA SA_big $X, absorb(firmid year) vce(cluster firmid)
di "SAbig  b=" %9.4f _b[SA_big] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA_big]/_se[SA_big])) " N=" e(N)

di "@@@ 6 DID 2021 x 低固定资产 @@@"
gen post21 = (year>=2021)
egen fa_med = median(FIXED), by(year)
gen byte lowfa = (FIXED <= fa_med) if !missing(FIXED)
gen DID21 = lowfa*post21
quietly reghdfe lpat DID21 $X, absorb(firmid year) vce(cluster firmid)
di "DID21 all  b=" %9.4f _b[DID21] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DID21]/_se[DID21])) " N=" e(N)
quietly reghdfe lpat DID21 $X if year>=2015, absorb(firmid year) vce(cluster firmid)
di "DID21 15+  b=" %9.4f _b[DID21] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DID21]/_se[DID21])) " N=" e(N)

di "@@@ 7 DID 2021 连续强度：流动资产占比 @@@"
gen liq = 1-FIXED
gen DIDc21 = liq*post21
quietly reghdfe lpat DIDc21 $X if year>=2015, absorb(firmid year) vce(cluster firmid)
di "DIDc21 b=" %9.4f _b[DIDc21] " p=" %6.4f 2*ttail(e(df_r),abs(_b[DIDc21]/_se[DIDc21])) " N=" e(N)

di "@@@ 8 负二项/泊松面板FE @@@"
xtset firmid year
quietly xtpoisson patent_apply SA $X i.year, fe
di "pois IRR=" %8.3f exp(_b[SA]) " z=" %6.2f _b[SA]/_se[SA] " N=" e(N)
quietly xtnbreg patent_apply SA $X i.year, fe
di "nbreg IRR=" %8.3f exp(_b[SA]) " z=" %6.2f _b[SA]/_se[SA] " N=" e(N)

di "@@@ 9 分布 @@@"
sum collat, detail

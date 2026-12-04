clear all
set more off
set linesize 220
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_ana.dta", clear

gen lgrant = ln(1+patent_grant)
gen lnongrant = ln(1+(patent_apply-inv_apply)) if patent_apply>=inv_apply
replace lnongrant = 0 if missing(lnongrant)
gen lnSize2 = lnSize^2
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

*=== 超额融资约束：剔除 SA 的规模/年龄机械成分 ===
di "@@@ SA 对规模年龄的机械拟合 @@@"
quietly regress SA lnSize lnSize2 lnAge
di "R2 = " %6.4f e(r2_a)
predict SA_res, resid
sum SA_res, detail

di "@@@ 1 超额SA（不含规模年龄控制）@@@"
global XN "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ INST Mshare"
quietly reghdfe lpat SA_res $XN, absorb(firmid year) vce(cluster firmid)
di "res  b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)
quietly reghdfe lpat SA_res $XN, absorb(firmid year indid#year) vce(cluster firmid)
di "res+iy b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)
quietly reghdfe lgrant SA_res $XN, absorb(firmid year) vce(cluster firmid)
di "res grant b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)

di "@@@ 2 超额SA（含规模年龄控制）@@@"
quietly reghdfe lpat SA_res $X, absorb(firmid year) vce(cluster firmid)
di "res+X b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)

di "@@@ 3 原始SA（不含规模年龄控制，作对照）@@@"
quietly reghdfe lpat SA $XN, absorb(firmid year) vce(cluster firmid)
di "SA raw b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)

di "@@@ 4 异质性：产权 @@@"
foreach g in 0 1 {
  quietly reghdfe lpat SA $X if SOE==`g', absorb(firmid year) vce(cluster firmid)
  di "SOE=`g' b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
}
di "@@@ 5 异质性：区域 @@@"
foreach g in 0 1 2 {
  quietly reghdfe lpat SA $X if 企业区域==`g', absorb(firmid year) vce(cluster firmid)
  di "region=`g' b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
}
di "@@@ 6 异质性：行业可抵押性 @@@"
bysort stkcd: egen fa_m = mean(FIXED)
bysort indid: egen collat = median(fa_m)
_pctile collat, nq(2)
gen byte hicoll = (collat>r(r1)) if !missing(collat)
foreach g in 0 1 {
  quietly reghdfe lpat SA $X if hicoll==`g', absorb(firmid year) vce(cluster firmid)
  di "hicoll=`g' b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
}
di "@@@ 7 异质性：重污染行业 @@@"
gen byte poll = inlist(Industry,"B06","B07","B08","B09","B10","B11","B12","C17","C18","C19","C22","C25","C26","C27","C28","C29","C30","C31","C32","D44")
quietly reghdfe lpat SA $X if poll==1, absorb(firmid year) vce(cluster firmid)
di "poll=1 b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
quietly reghdfe lpat SA $X if poll==0, absorb(firmid year) vce(cluster firmid)
di "poll=0 b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)

di "@@@ 8 负二项双向FE IRR @@@"
xtset firmid year
quietly xtnbreg patent_apply SA $X i.year, fe
di "nb IRR=" %8.3f exp(_b[SA]) " z=" %6.2f _b[SA]/_se[SA] " N=" e(N)
quietly xtnbreg patent_grant SA $X i.year, fe
di "nb grant IRR=" %8.3f exp(_b[SA]) " z=" %6.2f _b[SA]/_se[SA] " N=" e(N)

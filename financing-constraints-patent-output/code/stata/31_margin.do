clear all
set more off
set linesize 220
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_final.dta", clear
global XN "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ INST Mshare"
gen byte anypat = (patent_apply>0) if !missing(patent_apply)
gen byte anygrt = (patent_grant>0) if !missing(patent_grant)

di "@@@ 广延边际：是否申请专利 @@@"
quietly reghdfe anypat SA_res $XN, absorb(firmid year) vce(cluster firmid)
di "ext b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)
quietly reghdfe anygrt SA_res $XN, absorb(firmid year) vce(cluster firmid)
di "extgrt b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)

di "@@@ 集约边际：申请量>0 子样本 @@@"
quietly reghdfe lpat SA_res $XN if patent_apply>0, absorb(firmid year) vce(cluster firmid)
di "int b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)
quietly reghdfe lgrant SA_res $XN if patent_grant>0, absorb(firmid year) vce(cluster firmid)
di "intgrt b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)

di "@@@ 期初有无专利分组 @@@"
gen byte pre = (patent_apply>0 & year<=2012)
bysort stkcd: egen had = max(pre)
foreach g in 1 0 {
  quietly reghdfe lpat SA_res $XN if had==`g', absorb(firmid year) vce(cluster firmid)
  di "had=`g' b=" %9.4f _b[SA_res] " t=" %6.2f _b[SA_res]/_se[SA_res] " N=" e(N)
}

di "@@@ 分布 @@@"
count if anypat==0 & !missing(anypat)
di "零申请占比=" %6.4f r(N)/_N
sum anypat if !missing(anypat)

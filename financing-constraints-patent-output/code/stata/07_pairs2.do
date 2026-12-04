*==============================================================
* 07_pairs2.do  第二组候选组合筛查
*==============================================================
clear all
set more off
set linesize 200
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
* 补齐 ESG 变量
use "D:/金融大数据/上市公司-漂绿数据2009-2024/最终结果：gws漂绿2024.dta", clear
rename code stkcd_s
gen stkcd = real(stkcd_s)
keep stkcd year gws esgdis esgper huazhenge bloomberge
drop if missing(stkcd)
duplicates drop stkcd year, force
save "$out/_gws2.dta", replace

use "$out/_ana.dta", clear
drop gws
merge 1:1 stkcd year using "$out/_gws2.dta", keep(master match) nogen

di "==== 描述：关键变量 ===="
sum SA lpat linv gws co2int TobinQ huazhenge, detail

* 构造
gen lnco2i = ln(1+co2int)
global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

di "@@@@ A. ESG -> 融资约束 @@@@"
quietly reghdfe SA huazhenge Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ, absorb(firmid year) vce(cluster firmid)
di "ESG->SA b=" %8.4f _b[huazhenge] " p=" %6.4f 2*ttail(e(df_r),abs(_b[huazhenge]/_se[huazhenge])) " N=" e(N)

di "@@@@ B. ESG -> 创新 @@@@"
quietly reghdfe lpat huazhenge $X, absorb(firmid year) vce(cluster firmid)
di "ESG->lpat b=" %8.4f _b[huazhenge] " p=" %6.4f 2*ttail(e(df_r),abs(_b[huazhenge]/_se[huazhenge])) " N=" e(N)

di "@@@@ C. 漂绿 -> 企业价值 @@@@"
quietly reghdfe TobinQ gws $X, absorb(firmid year) vce(cluster firmid)
di "gws->TobinQ b=" %8.4f _b[gws] " p=" %6.4f 2*ttail(e(df_r),abs(_b[gws]/_se[gws])) " N=" e(N)

di "@@@@ D. 漂绿 -> 融资约束 @@@@"
quietly reghdfe SA gws Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ, absorb(firmid year) vce(cluster firmid)
di "gws->SA b=" %8.4f _b[gws] " p=" %6.4f 2*ttail(e(df_r),abs(_b[gws]/_se[gws])) " N=" e(N)

di "@@@@ E. 碳排放强度 -> 融资约束 @@@@"
quietly reghdfe SA lnco2i Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ if has_co2==1, absorb(firmid year) vce(cluster firmid)
di "co2->SA b=" %8.4f _b[lnco2i] " p=" %6.4f 2*ttail(e(df_r),abs(_b[lnco2i]/_se[lnco2i])) " N=" e(N)

di "@@@@ F. 机构投资者 -> 创新 @@@@"
quietly reghdfe lpat INST $X, absorb(firmid year) vce(cluster firmid)
di "INST->lpat b=" %8.4f _b[INST] " p=" %6.4f 2*ttail(e(df_r),abs(_b[INST]/_se[INST])) " N=" e(N)

di "@@@@ G. 管理层持股 -> 创新 @@@@"
quietly reghdfe lpat Mshare $X, absorb(firmid year) vce(cluster firmid)
di "Mshare->lpat b=" %8.4f _b[Mshare] " p=" %6.4f 2*ttail(e(df_r),abs(_b[Mshare]/_se[Mshare])) " N=" e(N)

di "@@@@ H. 融资约束 -> 企业价值 @@@@"
quietly reghdfe TobinQ SA $X, absorb(firmid year) vce(cluster firmid)
di "SA->TobinQ b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

di "@@@@ I. 融资约束 -> 创新（分发明专利/实用新型）@@@@"
quietly reghdfe ln(1+patent_grant) SA $X, absorb(firmid year) vce(cluster firmid)
di "SA->grant b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

di "@@@@ J. SA 的描述与标准差 @@@@"
sum SA, detail

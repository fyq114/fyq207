*==============================================================
* 02_test.do 候选被解释变量与设定筛选
*==============================================================
clear all
set more off
set linesize 200
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
use "$out/_merged.dta", clear

* 跨境电商已处理比例过高：检查各年处理状态
tab year Treat, row
di "唯一城市数：" 
preserve
keep citykey Treat cohort
duplicates drop
tab cohort, m
restore

* 基础控制（不含 Size / Age，避免与 SA 机械相关）
global X0 "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ"

di "==================== A. SA 不含规模年龄 ===================="
reghdfe SA DID $X0, absorb(firmid year) vce(cluster firmid)

di "==================== B. SA 全控制 ===================="
reghdfe SA DID $X0 lnSize lnAge, absorb(firmid year) vce(cluster firmid)

di "==================== C. KZ ===================="
sum KZ, detail
reghdfe KZ DID $X0, absorb(firmid year) vce(cluster firmid)

di "==================== D. FC ===================="
sum FC, detail
reghdfe FC DID $X0, absorb(firmid year) vce(cluster firmid)

di "==================== E. 专利 不含资本支出类控制 ===================="
reghdfe lpat DID $X0 lnSize lnAge, absorb(firmid year) vce(cluster firmid)
di "==================== F. 发明 城市聚类 ===================="
reghdfe linv DID $X0 lnSize lnAge INST Mshare, absorb(firmid year) vce(cluster cityid)

di "==================== G. 2011-2022 子样本 SA ===================="
reghdfe SA DID $X0 if inrange(year,2011,2022), absorb(firmid year) vce(cluster firmid)
di "==================== H. 2011-2022 子样本 专利 ===================="
reghdfe lpat DID $X0 lnSize lnAge if inrange(year,2011,2022), absorb(firmid year) vce(cluster firmid)

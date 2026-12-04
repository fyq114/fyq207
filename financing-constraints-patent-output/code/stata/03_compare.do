*==============================================================
* 03_compare.do  两种政策冲击 × 多个被解释变量 的可行性对比
*==============================================================
clear all
set more off
set linesize 200
global raw "D:/金融大数据"
global out "C:/Users/32639/WorkBuddy/金融大数据/output"

*=========== 绿色金融试验区 + 融资约束/专利 ===========
use "$raw/上市公司 控制变量_含绿色金融DID.dta", clear
merge 1:1 stkcd year using "$out/_fc.dta", keep(master match) nogen
merge 1:1 stkcd year using "$out/_pat.dta", keep(master match) nogen
keep if inrange(year,2011,2024)
gen SA = abs(SA_raw)
gen lpat = ln(1+patent_apply)
gen linv = ln(1+inv_apply)
gen lnSize = Size
gen lnBoard = ln(Board)
gen lnAge  = ln(1+ListAge)
egen firmid = group(stkcd)
egen cityid = group(所属城市)
egen indid  = group(Industry)
global X0 "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ"
global X1 "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

di "########## GF-A1 SA 无规模年龄 ##########"
reghdfe SA DID $X0, absorb(firmid year) vce(cluster firmid)
di "########## GF-A2 SA 全控制 ##########"
reghdfe SA DID $X1, absorb(firmid year) vce(cluster firmid)
di "########## GF-B1 专利 ##########"
reghdfe lpat DID $X1, absorb(firmid year) vce(cluster firmid)
di "########## GF-B2 发明 ##########"
reghdfe linv DID $X1, absorb(firmid year) vce(cluster firmid)

di "########## GF 处理组分布 ##########"
preserve
keep stkcd year 所属城市 省份 DID Treat Post
duplicates drop 所属城市, force
list 所属城市 省份 Treat in 1/60, noobs
restore
save "$out/_gf.dta", replace

*=========== 跨境电商 × 碳排放 ===========
use "$raw/分析数据_碳排放_绿色金融DID.dta", clear
keep stkcd year co2int lnco2int has_co2
duplicates drop stkcd year, force
save "$out/_co2.dta", replace

use "$out/_merged.dta", clear
merge 1:1 stkcd year using "$out/_co2.dta", keep(master match) nogen
di "########## CB-CO2 碳排放强度 ##########"
reghdfe co2int DID $X0 lnSize lnAge if has_co2==1, absorb(firmid year) vce(cluster firmid)
di "########## CB-SA 无控制 ##########"
reghdfe SA DID, absorb(firmid year) vce(cluster firmid)
di "########## CB-专利 无控制 ##########"
reghdfe lpat DID, absorb(firmid year) vce(cluster firmid)

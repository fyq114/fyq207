*==============================================================
* 01_prep.do  数据合并与变量构造（试跑版）
*==============================================================
clear all
set more off
set linesize 200
global raw "D:/金融大数据"
global out "C:/Users/32639/WorkBuddy/金融大数据/output"

*---- 主表 ----
use "$raw/上市公司 控制变量_剔除金融剔除ST或PT已缩尾_含DID.dta", clear
di "主表观测：" _N
keep stkcd year 省份 所属城市 citykey Treat Post DID cohort evtime ///
     Industry 行业代码 企业区域 SOE Size Lev ROA ROE ATO Cashflow INV FIXED ///
     Growth Loss Board Indep Dual Top1 Top5 Top10 Balance1 TobinQ ListAge FirmAge ///
     INST Mshare Mfee Occupy Big4 Employ Cap1 Cap2
save "$out/_base.dta", replace

*---- 融资约束 ----
use "$raw/【2025最新】上市公司融资约束2000-2025/上市公司融资约束2000-2025（已剔除STPT已剔除金融业已缩尾）.dta", clear
keep stkcd year SA指数 KZ指数 FC指数 WW指数
rename SA指数 SA_raw
rename KZ指数 KZ
rename FC指数 FC
rename WW指数 WW
duplicates drop stkcd year, force
save "$out/_fc.dta", replace

*---- 专利 ----
use "$raw/【2025最新】企业专利申请与获得数量/企业专利申请与获得数量（已剔除STPT已剔除金融业已缩尾）.dta", clear
keep stkcd year 当年独立申请的发明数量 企业专利申请总量 企业专利授权总量 当年独立获得的发明数量
rename 企业专利申请总量 patent_apply
rename 企业专利授权总量 patent_grant
rename 当年独立申请的发明数量 inv_apply
rename 当年独立获得的发明数量 inv_grant
duplicates drop stkcd year, force
save "$out/_pat.dta", replace

*---- 合并 ----
use "$out/_base.dta", clear
merge 1:1 stkcd year using "$out/_fc.dta", keep(master match) nogen
merge 1:1 stkcd year using "$out/_pat.dta", keep(master match) nogen

* 样本期
keep if inrange(year, 2011, 2024)
di "样本期观测：" _N

* 被解释变量
gen SA = abs(SA_raw)
label var SA "融资约束（SA指数绝对值，越大越受限）"
gen lpat  = ln(1+patent_apply)
gen linv  = ln(1+inv_apply)
label var lpat "企业专利申请总量+1取对数"
label var linv "发明专利申请量+1取对数"

* 控制变量
gen lnSize = Size
gen lnBoard = ln(Board)
gen lnAge  = ln(1+ListAge)
label var lnSize "企业规模"
label var Lev "资产负债率"
label var ROA "总资产收益率"
label var Growth "营业收入增长率"
label var Cashflow "现金流比率"
label var ATO "总资产周转率"
label var lnBoard "董事会规模"
label var Indep "独立董事占比"
label var Dual "两职合一"
label var Top1 "第一大股东持股比例"
label var SOE "产权性质"
label var lnAge "上市年限"
label var TobinQ "托宾Q值"
label var INST "机构投资者持股"
label var Mshare "管理层持股"

global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 SOE lnAge TobinQ"

* 是否存在城市/行业固定效应变量
egen firmid = group(stkcd)
egen cityid = group(citykey)
egen indid  = group(Industry)

sum SA lpat linv Size Lev ROA Growth DID Treat Post, sep(0)

di "===== 基准A：SA ====="
reghdfe SA DID $X, absorb(firmid year) vce(cluster firmid)
di "===== 基准A2：KZ ====="
capture reghdfe KZ DID $X, absorb(firmid year) vce(cluster firmid)
di "===== 基准B：专利 ====="
reghdfe lpat DID $X, absorb(firmid year) vce(cluster firmid)
di "===== 基准B2：发明 ====="
reghdfe linv DID $X, absorb(firmid year) vce(cluster firmid)

save "$out/_merged.dta", replace

*==============================================================
* 02_build_analysis.do
* 从 01_prep.do 的三个中间文件直接构建论文所用分析样本
* （不依赖碳排放、漂绿等仅用于选题筛查的辅助数据）
* 输出：$out/_final2.dta，应与 30_final.do 中的 _final.dta 完全一致
*==============================================================
clear all
set more off
set linesize 200
global raw "D:/金融大数据"
global out "C:/Users/32639/WorkBuddy/金融大数据/output"

*---- 1. 合并三张表 ----
use "$out/_base.dta", clear
merge 1:1 stkcd year using "$out/_fc.dta",  keep(master match) nogen
merge 1:1 stkcd year using "$out/_pat.dta", keep(master match) nogen

keep if inrange(year, 2011, 2024)
di "样本期观测：" _N

*---- 2. 变量构造 ----
gen SA   = abs(SA_raw)
gen lpat = ln(1+patent_apply)
gen linv = ln(1+inv_apply)
gen lgrant = ln(1+patent_grant)
gen lnongrant = ln(1+(patent_apply-inv_apply)) if patent_apply>=inv_apply
replace lnongrant = 0 if missing(lnongrant)

gen lnSize  = Size
gen lnBoard = ln(Board)          // 注意：Board 原始字段已是对数，见 docs/02-research-design.md 5.1
gen lnAge   = ln(1+ListAge)
gen lnSize2 = lnSize^2

egen firmid = group(stkcd)
egen cityid = group(所属城市)
egen indid  = group(Industry)

*---- 3. 超额融资约束 ----
quietly regress SA lnSize lnSize2 lnAge
predict SA_res, resid
label var SA_res "超额融资约束(SA剔除规模年龄机械成分)"

*---- 4. 滞后项 ----
xtset firmid year
gen LSA     = L.SA
gen LSA_res = L.SA_res

compress
save "$out/_final2.dta", replace

*---- 5. 自检：基准系数应复现 -0.6262 ----
global X  "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"
quietly reghdfe lpat SA $X, absorb(firmid year) vce(cluster firmid)
di "@@@ 自检 lpat b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
quietly reghdfe lgrant SA $X, absorb(firmid year) vce(cluster firmid)
di "@@@ 自检 lgrant b=" %9.4f _b[SA] " t=" %6.2f _b[SA]/_se[SA] " N=" e(N)
di "共 " _N " 个观测"

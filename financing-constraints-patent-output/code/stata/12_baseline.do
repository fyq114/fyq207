*==============================================================
* 12_baseline.do
* 融资约束对企业专利申请量 / 授权量的影响（双向固定效应）
* 输出：output/bench_coef.csv  （长表：model,var,b,se,p）
*       output/bench_stat.csv  （model,N,r2_a,r2_w）
*==============================================================
clear all
set more off
set linesize 220
global raw "D:/金融大数据"
global out "C:/Users/32639/WorkBuddy/金融大数据/output"

*---------------- 1. 主表（控制变量 + 城市/行业） ----------------
use "$raw/上市公司 控制变量_剔除金融剔除ST或PT已缩尾_含DID.dta", clear
keep stkcd year 省份 所属城市 Industry 行业代码 企业区域 SOE Size Lev ROA ROE ATO ///
     Cashflow INV FIXED Growth Loss Board Indep Dual Top1 Top5 Top10 Balance1 ///
     TobinQ ListAge FirmAge INST Mshare Mfee Occupy Big4 Employ
duplicates drop stkcd year, force
tempfile base
save `base', replace

*---------------- 2. 融资约束 ----------------
use "$raw/【2025最新】上市公司融资约束2000-2025/上市公司融资约束2000-2025（已剔除STPT已剔除金融业已缩尾）.dta", clear
keep stkcd year SA指数 KZ指数 FC指数 WW指数
rename (SA指数 KZ指数 FC指数 WW指数) (SA_raw KZ FC WW)
duplicates drop stkcd year, force
tempfile fc
save `fc', replace

*---------------- 3. 专利 ----------------
use "$raw/【2025最新】企业专利申请与获得数量/企业专利申请与获得数量（已剔除STPT已剔除金融业已缩尾）.dta", clear
keep stkcd year 企业专利申请总量 企业专利授权总量 当年独立申请的发明数量 当年独立获得的发明数量
rename (企业专利申请总量 企业专利授权总量 当年独立申请的发明数量 当年独立获得的发明数量) ///
       (pat_apply pat_grant inv_apply inv_grant)
duplicates drop stkcd year, force
tempfile pat
save `pat', replace

*---------------- 4. 合并与构造 ----------------
use `base', clear
merge 1:1 stkcd year using `fc',  keep(master match) nogen
merge 1:1 stkcd year using `pat', keep(master match) nogen
keep if inrange(year, 2011, 2024)
drop if missing(SA_raw, pat_apply, pat_grant, Size, Lev, ROA)

* 被解释变量
gen lpat   = ln(1 + pat_apply)
gen lgrant = ln(1 + pat_grant)
label var lpat   "专利申请量 ln(1+申请数)"
label var lgrant "专利授权量 ln(1+授权数)"

* 核心解释变量
gen SA = abs(SA_raw)
label var SA "融资约束 SA 指数"

* 控制变量
gen lnSize  = Size
gen lnBoard = ln(Board)
gen lnAge   = ln(1 + ListAge)
label var lnSize  "企业规模"
label var Lev     "资产负债率"
label var ROA     "总资产收益率"
label var Growth  "营业收入增长率"
label var Cashflow "现金流比率"
label var ATO     "总资产周转率"
label var lnBoard "董事会规模"
label var Indep   "独立董事占比"
label var Dual    "两职合一"
label var Top1    "第一大股东持股"
label var TobinQ  "托宾Q值"
label var lnAge   "上市年限"
label var INST    "机构投资者持股"
label var Mshare  "管理层持股"

egen firmid = group(stkcd)
egen indid  = group(Industry)
egen cityid = group(所属城市)

global X "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"

*---------------- 5. 样本描述 ----------------
di "@@@ 样本规模 @@@"
count
di "企业数 = " 
qui levelsof stkcd
di r(r)
tab year

*---------------- 6. 回归 ----------------
capture program drop wr
program define wr
    args m
    local vlist "SA lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare _cons"
    foreach v of local vlist {
        capture local b = _b[`v']
        capture local s = _se[`v']
        if _rc==0 {
            local p = 2*ttail(e(df_r), abs(`b'/`s'))
            file write fh "`m',`v'," (`b') "," (`s') "," (`p') _n
        }
    }
end

file open fh using "$out/bench_coef.csv", write replace
file write fh "model,var,b,se,p" _n

file open fs using "$out/bench_stat.csv", write replace
file write fs "model,N,r2_a,r2_w,nfirm" _n

local m = 0
foreach y in lpat lgrant {
    * (a) 仅双向固定效应
    local ++m
    qui reghdfe `y' SA, absorb(firmid year) vce(cluster firmid)
    wr m`m'
    di "模型`m': `y' 仅FE  b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
    file write fs "m`m'," (e(N)) "," (e(r2_a)) "," (e(r2_w)) ",`e(N_clust)'" _n

    * (b) 加控制变量
    local ++m
    qui reghdfe `y' SA $X, absorb(firmid year) vce(cluster firmid)
    wr m`m'
    di "模型`m': `y' +控制  b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
    file write fs "m`m'," (e(N)) "," (e(r2_a)) "," (e(r2_w)) ",`e(N_clust)'" _n

    * (c) 控制 + 行业×年份 固定效应
    local ++m
    qui reghdfe `y' SA $X, absorb(firmid year indid#year) vce(cluster firmid)
    wr m`m'
    di "模型`m': `y' +行业年  b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
    file write fs "m`m'," (e(N)) "," (e(r2_a)) "," (e(r2_w)) ",`e(N_clust)'" _n
}
file close fh
file close fs

*---------------- 7. 稳健性（供备注引用） ----------------
di "@@@ 稳健性：换 KZ / WW / FC @@@"
foreach x in KZ WW FC {
    qui reghdfe lpat `x' $X, absorb(firmid year) vce(cluster firmid)
    di "`x'->lpat  b=" %8.4f _b[`x'] " p=" %6.4f 2*ttail(e(df_r),abs(_b[`x']/_se[`x'])) " N=" e(N)
    qui reghdfe lgrant `x' $X, absorb(firmid year) vce(cluster firmid)
    di "`x'->lgrant b=" %8.4f _b[`x'] " p=" %6.4f 2*ttail(e(df_r),abs(_b[`x']/_se[`x'])) " N=" e(N)
}
di "@@@ 稳健性：PPML（保留零专利样本）@@@"
qui ppmlhdfe pat_apply SA $X, absorb(firmid year) vce(cluster firmid)
di "PPML 申请 b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)
qui ppmlhdfe pat_grant SA $X, absorb(firmid year) vce(cluster firmid)
di "PPML 授权 b=" %8.4f _b[SA] " p=" %6.4f 2*ttail(e(df_r),abs(_b[SA]/_se[SA])) " N=" e(N)

save "$out/_final.dta", replace

clear all
set more off
set linesize 240
global out "C:/Users/32639/WorkBuddy/金融大数据/output"
global tab "C:/Users/32639/WorkBuddy/金融大数据/output/tabs"
capture mkdir "$tab"
use "$out/_ana.dta", clear

*==============================================================
* 变量构造
*==============================================================
gen lgrant   = ln(1+patent_grant)
gen lnongrant= ln(1+(patent_apply-inv_apply)) if patent_apply>=inv_apply
replace lnongrant = 0 if missing(lnongrant)
gen lnSize2  = lnSize^2
gen byte east = (企业区域==2)

global X  "lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare"
global XN "Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ INST Mshare"

*--- 超额融资约束：剔除 SA 指数由规模/年龄构造的机械成分 ---
quietly regress SA lnSize lnSize2 lnAge
predict SA_res, resid
label var SA_res "超额融资约束(SA剔除规模年龄机械成分)"

*--- 滞后项 ---
xtset firmid year
gen LSA = L.SA
gen LSA_res = L.SA_res

save "$out/_final.dta", replace

*==============================================================
* 表2 基准回归
*==============================================================
eststo clear
eststo m1: quietly reghdfe lpat   SA, absorb(firmid year) vce(cluster firmid)
eststo m2: quietly reghdfe lpat   SA $X, absorb(firmid year) vce(cluster firmid)
eststo m3: quietly reghdfe lpat   SA $X, absorb(firmid year indid#year) vce(cluster firmid)
eststo m4: quietly reghdfe lgrant SA $X, absorb(firmid year) vce(cluster firmid)
eststo m5: quietly reghdfe lgrant SA $X, absorb(firmid year indid#year) vce(cluster firmid)
eststo m6: quietly reghdfe linv   SA $X, absorb(firmid year) vce(cluster firmid)
esttab m1 m2 m3 m4 m5 m6 using "$tab/t2.csv", replace ///
    keep(SA) b(%9.4f) se(%9.4f) star(* 0.10 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.4f)) nogaps plain

*==============================================================
* 表3 超额融资约束
*==============================================================
eststo clear
eststo e1: quietly reghdfe lpat   SA_res $XN, absorb(firmid year) vce(cluster firmid)
eststo e2: quietly reghdfe lpat   SA_res $XN, absorb(firmid year indid#year) vce(cluster firmid)
eststo e3: quietly reghdfe lgrant SA_res $XN, absorb(firmid year) vce(cluster firmid)
eststo e4: quietly reghdfe lgrant SA_res $XN, absorb(firmid year indid#year) vce(cluster firmid)
eststo e5: quietly reghdfe linv   SA_res $XN, absorb(firmid year) vce(cluster firmid)
eststo e6: quietly reghdfe lnongrant SA_res $XN, absorb(firmid year) vce(cluster firmid)
esttab e1 e2 e3 e4 e5 e6 using "$tab/t3.csv", replace ///
    keep(SA_res) b(%9.4f) se(%9.4f) star(* 0.10 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.4f)) nogaps plain

*==============================================================
* 表4 面板负二项固定效应（IRR，对标贾俊生2017）
*==============================================================
eststo clear
eststo n1: quietly xtnbreg patent_apply SA $X i.year, fe
eststo n2: quietly xtnbreg patent_grant SA $X i.year, fe
eststo n3: quietly xtnbreg inv_apply    SA $X i.year, fe
esttab n1 n2 n3 using "$tab/t4.csv", replace ///
    keep(SA) b(%9.4f) se(%9.4f) star(* 0.10 ** 0.05 *** 0.01) ///
    stats(N) nogaps plain

*==============================================================
* 表5 稳健性
*==============================================================
eststo clear
eststo r1: quietly reghdfe lpat WW  $X, absorb(firmid year) vce(cluster firmid)
eststo r2: quietly reghdfe lpat LSA $X, absorb(firmid year) vce(cluster firmid)
eststo r3: quietly reghdfe lpat SA_res $XN if !inrange(year,2020,2022), absorb(firmid year) vce(cluster firmid)
eststo r4: quietly reghdfe lpat SA_res $XN if SOE==0, absorb(firmid year) vce(cluster firmid)
eststo r5: quietly reghdfe linv SA_res $XN, absorb(firmid year indid#year) vce(cluster firmid)
eststo r6: quietly reghdfe lgrant LSA_res $XN, absorb(firmid year) vce(cluster firmid)
esttab r1 r2 r3 r4 r5 r6 using "$tab/t5.csv", replace ///
    keep(WW LSA SA_res LSA_res) b(%9.4f) se(%9.4f) star(* 0.10 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.4f)) nogaps plain

*==============================================================
* 表6 异质性（区域）
*==============================================================
eststo clear
eststo h1: quietly reghdfe lpat SA_res $XN if 企业区域==2, absorb(firmid year) vce(cluster firmid)
eststo h2: quietly reghdfe lpat SA_res $XN if 企业区域==1, absorb(firmid year) vce(cluster firmid)
eststo h3: quietly reghdfe lpat SA_res $XN if 企业区域==0, absorb(firmid year) vce(cluster firmid)
esttab h1 h2 h3 using "$tab/t6.csv", replace ///
    keep(SA_res) b(%9.4f) se(%9.4f) star(* 0.10 ** 0.05 *** 0.01) ///
    stats(N r2_a, fmt(%9.0f %9.4f)) nogaps plain

*==============================================================
* 表1 描述性统计
*==============================================================
estpost summarize lpat lgrant linv lnongrant SA SA_res KZ WW ///
    lnSize Lev ROA Growth Cashflow ATO lnBoard Indep Dual Top1 TobinQ lnAge INST Mshare if !missing(lpat), detail
esttab using "$tab/t1.csv", replace ///
    cells("count mean sd p50 min max") noobs nogaps plain

di "===== 全部表格已导出 ====="

"""
执方数据补丁：给十场战役补 rules.可扮演 / script.mirror / 对方 AI 配置。

为什么用脚本改 JSON，而不是手改十个文件：
  1. 十份剧本各 500~900 行，手改必然漏一处（漏了不会崩，只会让某一方
     开局没有决断、或者 AI 站着不动，跑起来才发现）。
  2. 补丁可重跑：这份脚本是幂等的 —— 每次都把这三段整体替换成最新版，
     不会像手改那样越改越乱。
  3. 校验留在 core/scenario.validate()，脚本只负责把数据放进去。

用法（在项目根目录下）：
    python tools/_roles_patch.py          只写入，不打印
    python tools/_roles_patch.py -v       写入并逐场打印结果
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "campaigns"


# ============================================================
# 官渡（200）：执袁绍
# ============================================================
# 轴：兵多而令不一。你的十三万从邺城一路拉过来，粮道比曹操长十倍。
# 史书给你的三个决断，每一个都是"分兵"：颜良独进、不听许攸、救乌巢迟疑。
# 分一次，就被曹操吃掉一路。所以这一方的赢法只有一个字：合。
GUANDU = {
    "roles": [
        {"faction": "wei", "fate": "胜", "stance": "守",
         "difficulty": "难",
         "why": "兵不满四万、仓里只剩二百五十石，南边刘表孙策都没附，许都收过降书 —— 输不起第二回",
         "brief": "兵不满四万，仓里只剩二百五十石。你要做的是不让这四万人被十三万碾过去，"
                  "然后等一个人来告诉你，对方的粮在哪里。"},
        {"faction": "yuan", "fate": "败", "stance": "攻",
         "difficulty": "易",
         "why": "四州之地、十一万兵、河北稳而粮道通 —— 唯一的风险是你自己把兵分开",
         "brief": "你带十三万南下，对面只有三万五。可你的粮从邺城一路拉到这里，"
                  "而颜良、文丑这样的上将，史书上是一个一个折在阵前的。"},
    ],
    "mirror": {
        "yuan": [
            {
                "id": "m_baima", "turn": 1, "title": "白马之围",
                "text": "颜良已围白马，曹操必来救。沮授说：颜良性狭，虽骁勇，不可独任。",
                "options": [
                    {"id": "dujin", "label": "令颜良独进，急攻白马", "historical": True,
                     "effects": [
                         {"type": "move", "army": "yan_yanliang", "city": "baima"},
                         {"type": "troops", "army": "yan_yanliang", "delta": -9000},
                         {"type": "state", "army": "yan_yanliang", "state": "溃散",
                          "why": "主将颜良阵亡"},
                         {"type": "morale", "faction": "yuan", "delta": -6},
                         {"type": "morale", "faction": "wei", "delta": 8},
                     ],
                     "reply": "关羽于万军之中斩颜良。你的第一员上将，没了。"},
                    {"id": "hebing", "label": "召颜良还黎阳，与主力合势", "historical": False,
                     "effects": [
                         {"type": "move", "army": "yan_yanliang", "city": "liyang"},
                         {"type": "morale", "faction": "yuan", "delta": 5},
                         {"type": "morale", "faction": "wei", "delta": -2},
                     ],
                     "reply": "颜良全军而还。曹操在白馬等了十日，不见一兵一卒过河 —— "
                              "他要的速战，你不给。"},
                    {"id": "duhe", "label": "亲督大军渡河，以众凌寡", "historical": False,
                     "effects": [
                         {"type": "move", "army": "yan_yanliang", "city": "baima"},
                         {"type": "supply", "faction": "yuan", "delta": -300},
                         {"type": "morale", "faction": "yuan", "delta": 6},
                         {"type": "morale", "faction": "wei", "delta": -6},
                         {"type": "flag", "name": "yuan_duhe"},
                     ],
                     "reply": "十三万人马渡河，旌旗蔽野。曹操弃白马，退守官渡 —— "
                              "但他退得很稳，没有乱。"},
                ],
            },
            {
                "id": "m_xuyou", "turn": 2, "title": "许攸之策",
                "text": "许攸来帐中，说：曹操兵少，许都空虚。分一支轻骑，昼夜兼行，可擒操也。"
                        "帐下诸将都说此计太险。",
                "options": [
                    {"id": "bucong", "label": "斥其贪贿，不用其计", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "yuan", "delta": -8},
                         {"type": "flag", "name": "xuyou_pan"},
                     ],
                     "reply": "许攸退出帐外，当夜就投了曹操。乌巢的虚实、守备的多少，"
                              "就这样到了对面手里。"},
                    {"id": "xuji", "label": "从之，遣轻骑袭许都", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "wei", "delta": -18},
                         {"type": "supply", "faction": "wei", "delta": -120},
                         {"type": "route", "faction": "wei", "delta": -0.10},
                         {"type": "flag", "name": "xu_xi"},
                     ],
                     "reply": "轻骑五百，夜行三百里。许都城头火起时，曹操的脸色第一次变了 —— "
                              "他的家小、他的粮，都在那里。"},
                    {"id": "huwochao", "label": "不用其计，增兵乌巢", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "yan_chunyu", "delta": 10000},
                         {"type": "supply", "faction": "yuan", "delta": -100},
                         {"type": "flag", "name": "wuchao_guard"},
                     ],
                     "reply": "乌巢加了一万人，营垒比从前厚了三重。淳于琼仍旧日日饮酒 —— "
                              "但这一次，酒醒之前没人能轻易进来。"},
                ],
            },
            {
                "id": "m_wuchao", "turn": 4, "title": "乌巢火起",
                "text": "曹操亲率五千步骑，打着袁军旗号，连夜走小路奔乌巢。"
                        "天亮时，你的粮仓已经烧起来了。",
                "options": [
                    {"id": "jiuyuan", "label": "遣轻骑救之，主力不动", "historical": True,
                     "requires": {"not_flag": "wuchao_guard",
                                  "why": "乌巢已增兵一万，用不着你这样救"},
                     "effects": [
                         {"type": "supply", "faction": "yuan", "delta": -1200},
                         {"type": "route", "faction": "yuan", "delta": -0.22},
                         {"type": "store", "city": "wuchao", "delta": -1100},
                         {"type": "troops", "army": "yan_chunyu", "delta": -8500},
                         {"type": "city", "city": "wuchao", "faction": "wei"},
                         {"type": "morale", "faction": "yuan", "delta": -20},
                     ],
                     "reply": "救兵到得晚了。淳于琼醉卧帐中，一万人散了八千五。"
                              "乌巢的粮，烧了一天一夜。"},
                    {"id": "qinjiu", "label": "亲率大军救乌巢", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "cao_main", "delta": -6000},
                         {"type": "morale", "faction": "wei", "delta": -8},
                         {"type": "troops", "army": "yan_chunyu", "delta": -3000},
                         {"type": "morale", "faction": "yuan", "delta": -2},
                     ],
                     "reply": "你亲自到了乌巢。火光还没烧透，曹操的兵就退了 —— "
                              "他五千人，赌的是你不敢来。"},
                    {"id": "jigong", "label": "不回救，倾力急攻官渡", "historical": False,
                     "effects": [
                         {"type": "city", "city": "guandu", "faction": "yuan"},
                         {"type": "supply", "faction": "yuan", "delta": -800},
                         {"type": "morale", "faction": "wei", "delta": -14},
                         {"type": "morale", "faction": "yuan", "delta": 4},
                     ],
                     "reply": "他烧你的粮，你拿他的城。官渡破了 —— 可你的粮也没了。"
                              "两军从此换了个位置挨饿。"},
                ],
            },
            {
                "id": "m_zhanghe", "turn": 6, "title": "张郃之疑",
                "text": "张郃、高览攻官渡不利，遣使请增兵。郭图说：二人素有异心。",
                "options": [
                    {"id": "yi", "label": "疑其有异，遣使责问", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "yuan", "delta": -12},
                         {"type": "troops", "army": "cao_main", "delta": 5000},
                         {"type": "morale", "faction": "wei", "delta": 8},
                     ],
                     "reply": "张郃、高览烧了攻具，率部降曹。你营里最能打的两员将，"
                              "去了对面。"},
                    {"id": "yong", "label": "用其计，增兵急攻官渡", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "cao_main", "delta": -8000},
                         {"type": "city", "city": "guandu", "faction": "yuan"},
                         {"type": "morale", "faction": "yuan", "delta": 10},
                         {"type": "morale", "faction": "wei", "delta": -10},
                     ],
                     "reply": "你把最后两万人压上去。官渡城头的旗换了颜色 —— "
                              "曹操带着残兵退向许都，身后是烧了一半的乌巢。"},
                ],
            },
        ],
    },
    "ready": 1,
    "ai": {
        "factions": {"wei": {"进取": 0.30, "性情": 0.25, "劫粮": 0.70}},
        "守拙": [
            {"faction": "wei", "forbid": "攻城", "至回合": 4,
             "why": "曹操兵少粮尽，先求自守。他在等一个人的到来，不到时候不肯浪战。"},
        ],
    },
}

# ============================================================
# 赤壁（208）：执曹操
# ============================================================
# 轴：二十万人，一半是刚投降的荆州水军。北人不习水，疫病已经在营里。
# 史书给你的三件事：连舟、信诈降、不解船。每一件单看都合理，
# 合在一起就是一把火。所以这一方的赢法不是"更勇"，是"别把船连起来"。
CHIBI = {
    "roles": [
        {"faction": "sun", "fate": "胜", "stance": "守",
         "difficulty": "难",
         "why": "五万对二十万，帐下多半人主张迎降 —— 先得说服自己人，才谈得上打外面那位",
         "brief": "你手里五万人，对面二十万。江水是你的城墙，火是你的兵 —— "
                  "但这把火要等一个人、等一阵风。"},
        {"faction": "cao", "fate": "败", "stance": "攻",
         "difficulty": "中",
         "why": "二十万对五万，纸面压倒；可新降的荆州水军不可靠、疫病已在营里、北兵上船就吐",
         "brief": "二十万，其中七万是刚降的荆州水军。船一晃，北兵就吐；"
                  "营里已经开始咳。你要在疫病烧起来之前，把这场仗打完。"},
        # 刘备在赤壁这一战里兵最少、话最少，可他是唯一"打赢了却几乎没出力"的人。
        # 给他一个位子，玩家才看得见同盟内部的不对等：功劳记在周瑜账上，荆州却要算他的。
        {"faction": "liu", "fate": "胜", "stance": "援",
         "difficulty": "难",
         "why": "两万人，背后只有夏口，没有第二块地方可退 —— 联盟败了，先死的是你",
         "brief": "你只剩两万人，屯在樊口。这一仗的主角不是你 —— "
                  "可打完之后，谁的地盘往谁那边挪，才是你要盯的事。"},
    ],
    "mirror": {
        "cao": [
            {
                "id": "m_jingzhou", "turn": 1, "title": "荆州水军",
                "text": "蔡瑁、张允率荆州降军七万，请统水军。帐下有人说：此二人久在江东，"
                        "与周瑜有旧。",
                "options": [
                    {"id": "cai", "label": "以蔡瑁、张允统荆州水军", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "cao", "delta": 4},
                         {"type": "morale", "faction": "sun", "delta": -3},
                         {"type": "flag", "name": "caishui"},
                     ],
                     "reply": "二将练水军于江上，阵列渐整。周瑜在江南看着，只说了一句："
                              "此二人久居江东，谙习水战，须先除之。"},
                    {"id": "zi", "label": "自领水军，不以舟师委降将", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "cao", "delta": -4},
                         {"type": "troops", "army": "cao_navy", "delta": -3000},
                         {"type": "flag", "name": "zishui"},
                     ],
                     "reply": "北人不习水，船一摇就吐。你站在船头吐了三天 —— "
                              "但至少这支船队，每一道命令都听你的。"},
                    {"id": "bu", "label": "弃舟登陆，以步骑压境", "historical": False,
                     "effects": [
                         {"type": "route", "faction": "cao", "delta": -0.10},
                         {"type": "morale", "faction": "cao", "delta": 3},
                         {"type": "flag", "name": "lubu"},
                     ],
                     "reply": "二十万人上了岸，江边一排排空船。周瑜的水军忽然没了对手 —— "
                              "可你的粮，要从岸上运。"},
                ],
            },
            {
                "id": "m_chuzhan", "turn": 2, "title": "初战不利",
                "text": "两军初战，曹军小却。军中已起疫病，士卒多病。有人劝：连舟以安军心。",
                "options": [
                    {"id": "lianzhou", "label": "连舟以安军心，待疫止再战", "historical": True,
                     "effects": [
                         {"type": "troops", "army": "cao_main", "delta": -8000},
                         {"type": "morale", "faction": "cao", "delta": -5},
                         {"type": "flag", "name": "lianzhou"},
                     ],
                     "reply": "船连着船，人在上面走如平地。军心是稳了 —— "
                              "周瑜在江南看着那片连成一片的灯火，等的就是这个。"},
                    {"id": "qiang", "label": "顶着疫病强攻南岸", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "cao_main", "delta": -15000},
                         {"type": "morale", "faction": "cao", "delta": -10},
                         {"type": "morale", "faction": "sun", "delta": 6},
                     ],
                     "reply": "病卒被驱上船，还没接战就倒了一半。周瑜没有追 —— "
                              "他知道，你会再来。"},
                    {"id": "beitun", "label": "退守江北，待疫止再战", "historical": False,
                     "effects": [
                         {"type": "supply", "faction": "cao", "delta": -200},
                         {"type": "morale", "faction": "cao", "delta": -2},
                         {"type": "flag", "name": "beitun"},
                     ],
                     "reply": "二十万人退到江北过冬。疫病会过去 —— 但粮不会自己长出来，"
                              "而周瑜的水军，还在江上。"},
                ],
            },
            {
                "id": "m_huanggai", "turn": 4, "title": "黄盖诈降",
                "text": "黄盖遣人送书，说江东老将，愿以部曲来降，约期举火为号。",
                "options": [
                    {"id": "xin", "label": "信其降，约期受之", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "cao", "delta": -3},
                         {"type": "flag", "name": "zhongji"},
                     ],
                     "reply": "降书写得很恳切，连黄盖的印都盖了。你把接应的船都调开，"
                              "腾出一片水面等他来。"},
                    {"id": "cha", "label": "察其诈，拘其来使", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "cao", "delta": 4},
                         {"type": "morale", "faction": "sun", "delta": -8},
                         {"type": "troops", "army": "sun_main", "delta": -1000},
                     ],
                     "reply": "来使被押下去。江南安静了三天 —— 那种安静，"
                              "是计谋被看破之后的安静。"},
                    {"id": "fensan", "label": "受其降，而分其船、散其众", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "sun", "delta": -4},
                         {"type": "flag", "name": "fensan"},
                     ],
                     "reply": "降可以受，船要分开，人要打散。黄盖来了 —— "
                              "可他带来的船，一艘也挨不着你的大营。"},
                ],
            },
            {
                "id": "m_wulin", "turn": 6, "title": "乌林火起",
                "text": "东南风起。江上一排火船，顺风而来。",
                "options": [
                    {"id": "bulian", "label": "连舟不解，待风自止", "historical": True,
                     "requires": {"flag": "lianzhou",
                                  "why": "船未连舟，火船撞进来也烧不成一片"},
                     "effects": [
                         {"type": "troops", "army": "cao_navy", "delta": -66000},
                         {"type": "state", "army": "cao_navy", "state": "溃散",
                          "why": "连舟俱焚，水军尽没"},
                         {"type": "troops", "army": "cao_main", "delta": -52000},
                         {"type": "morale", "faction": "cao", "delta": -30},
                         {"type": "supply", "faction": "cao", "delta": -900},
                         {"type": "route", "faction": "cao", "delta": -0.30},
                     ],
                     "reply": "火从第一艘船烧到最后一艘，只用了半个时辰。"
                              "二十万人，是被一条铁索串在一起烧的。"},
                    {"id": "jie", "label": "急解连舟，散泊各岸", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "cao_navy", "delta": -12000},
                         {"type": "morale", "faction": "cao", "delta": -6},
                         {"type": "troops", "army": "sun_main", "delta": -3000},
                     ],
                     "reply": "火船撞进来的时候，你的船已经散开了。烧了三百艘 —— "
                              "剩下的，还在水上。"},
                    {"id": "lu", "label": "弃船走陆，自华容道退", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "cao_navy", "delta": -30000},
                         {"type": "state", "army": "cao_navy", "state": "溃散",
                          "why": "弃舟登陆，水军散去"},
                         {"type": "troops", "army": "cao_main", "delta": -18000},
                         {"type": "morale", "faction": "cao", "delta": -12},
                         {"type": "supply", "faction": "cao", "delta": -400},
                     ],
                     "reply": "船不要了，人往陆上走。华容的泥没过膝盖，但至少没有火。"},
                ],
            },
        ],
    },
    "ready": 1,
    "ai": {
        "factions": {"sun": {"进取": 0.62, "性情": 0.30, "劫粮": 0.45}},
    },
}


# ============================================================
# 潼关（211）：执马超
# ============================================================
# 轴：联军。你的铁骑在平原上天下无敌，可这仗不在平原上。
# 史书给你的三件事：急攻关、许其和、阵前叙旧。每一件都在拆你和韩遂。
TONGGUAN = {
    "roles": [
        {"faction": "cao", "fate": "胜", "stance": "攻",
         "difficulty": "中",
         "why": "十万对十万，正面撞不过关西铁骑、潼关又是一夫当关 —— 你的胜机在离间，不在野战",
         "brief": "你带十万西来，对面是关西铁骑。正面撞，你撞不过 —— "
                  "所以你要让他们自己散开。"},
        {"faction": "ma", "fate": "败", "stance": "守",
         "difficulty": "中",
         "why": "铁骑在关、地势在你这边 —— 可联军十部各听各的，曹操只要买通一张嘴",
         "brief": "五万铁骑守在潼关。曹操怕的不是你的兵，是你和韩遂两个人站在一起。"
                  "他这一路来，只为把你们分开。"},
        # 韩遂：关西联军另一半。他和马超不是上下级，是两个并坐的椅子 ——
        # 这一战的胜负手在"这两把椅子能不能一直并着"，所以他能执，且执的是同一份决断。
        # stance 跟马超一样写"守"：同一块阵地上的同盟，界面上显示成一攻一守就是数据错了。
        {"faction": "han", "fate": "败", "stance": "守",
         "difficulty": "难",
         "why": "三万人是联军里薄的那一半，且史书里先被说动的就是你",
         "brief": "你和马超各带一军守着关中，合起来才挡得住曹操。他派人来跟你说话 —— "
                  "只说几句话，不用打，就能把你们拆开。"},
    ],
    "mirror": {
        "ma": [
            {
                "id": "m_tongguan", "turn": 2, "title": "急攻潼关",
                "text": "曹操盛兵向潼关，旌旗数十里。韩遂说：不如并力急攻，破其前锋。",
                "options": [
                    {"id": "jigong", "label": "并力急攻潼关", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "ma", "delta": -6},
                         {"type": "troops", "army": "ma_main", "delta": -8000},
                         {"type": "morale", "faction": "cao", "delta": 4},
                     ],
                     "reply": "你攻的是关。徐晃、朱灵已经从蒲阪津过了河 —— "
                              "曹操把旗子插在关前，人却去了河西。"},
                    {"id": "shoupu", "label": "分兵守蒲阪津，不使曹军西渡", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "ma_main", "delta": -2000},
                         {"type": "morale", "faction": "ma", "delta": 4},
                         {"type": "flag", "name": "shoupu"},
                     ],
                     "reply": "蒲阪津的渡口立起了鹿角。徐晃的船在河心转了三圈，回去了。"},
                    {"id": "xiqidao", "label": "留韩遂守关，自率铁骑袭其粮道", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "cao_main", "delta": -6000},
                         {"type": "supply", "faction": "cao", "delta": -180},
                         {"type": "morale", "faction": "ma", "delta": 5},
                         {"type": "flag", "name": "xiqidao"},
                     ],
                     "reply": "铁骑绕到弘农以西。曹操的粮车烧了三十辆 —— "
                              "他不能再这样慢慢地等下去了。"},
                ],
            },
            {
                "id": "m_qinghe", "turn": 4, "title": "曹操请和",
                "text": "曹操遣使持书，愿割河东之地，各罢兵。韩遂颇有意。",
                "options": [
                    {"id": "xu", "label": "许其和，欲割地而罢兵", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "ma", "delta": -6},
                         {"type": "morale", "faction": "han", "delta": -10},
                         {"type": "flag", "name": "zhongji2"},
                     ],
                     "reply": "信写得很客气，说愿意割河东。韩遂信了 —— "
                              "你半信半疑地收了兵。两军之间，第一次有了空隙。"},
                    {"id": "ju", "label": "拒其和，示以必战", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "ma", "delta": 6},
                         {"type": "morale", "faction": "han", "delta": 4},
                         {"type": "morale", "faction": "cao", "delta": -3},
                     ],
                     "reply": "你把来使赶了回去。韩遂看着你，也把刀按回了鞘里。"},
                    {"id": "zhai", "label": "许和而严备，将计就计", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "ma", "delta": 2},
                         {"type": "flag", "name": "yanbei"},
                     ],
                     "reply": "你回了信，说愿意谈。同时把哨探放出二十里 —— "
                              "曹操想拖，你就陪他拖，但不陪他松。"},
                ],
            },
            {
                "id": "m_lijian", "turn": 5, "title": "阵前交语",
                "text": "曹操单骑出阵，约韩遂叙旧。二人马上交谈良久，笑声可闻。",
                "options": [
                    {"id": "yu", "label": "由韩遂与曹操阵前叙旧", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "han", "delta": -26},
                         {"type": "morale", "faction": "ma", "delta": -16},
                         {"type": "troops", "army": "han_main", "delta": -4000},
                     ],
                     "reply": "他们说了半个时辰。曹操回阵时，还回头看了一眼 —— "
                              "那一眼，是给全军看的。你营里开始有人问：韩将军是不是有事瞒着？"},
                    {"id": "jue", "label": "绝不与语，只以弓矢相待", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "ma", "delta": 3},
                         {"type": "morale", "faction": "han", "delta": 3},
                         {"type": "flag", "name": "bujiao"},
                     ],
                     "reply": "曹操在阵前喊了三声，你一次也没有回头。韩遂的兵看见你如此，"
                              "心也定了。"},
                ],
            },
            {
                "id": "m_juezhan", "turn": 6, "title": "渭南决战",
                "text": "曹操渡渭立营，以轻兵诱战。你的铁骑在营前列阵。",
                "options": [
                    {"id": "chong", "label": "铁骑冲阵，一决胜负", "historical": True,
                     "effects": [
                         {"type": "troops", "army": "ma_main", "delta": -36000},
                         {"type": "state", "army": "ma_main", "state": "溃散",
                          "why": "铁骑失其阵，自相蹂践"},
                         {"type": "troops", "army": "ma_de", "delta": -18000},
                         {"type": "troops", "army": "han_main", "delta": -21000},
                         {"type": "state", "army": "han_main", "state": "溃散",
                          "why": "韩遂军先散"},
                     ],
                     "reply": "轻兵一触即走，你的铁骑追了进去 —— 两边忽然立起拒马。"
                              "铁骑失了阵，自相蹂践。韩遂那边，先散了。"},
                    {"id": "tui", "label": "退守安定，以骑扰其粮道", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "ma_main", "delta": -6000},
                         {"type": "morale", "faction": "ma", "delta": -4},
                         {"type": "supply", "faction": "cao", "delta": -250},
                         {"type": "route", "faction": "cao", "delta": -0.12},
                         {"type": "flag", "name": "tuianding"},
                     ],
                     "reply": "渭南丢了，但铁骑还在。曹操的粮车从弘农往西，"
                              "一天比一天难走 —— 他进了关中，却出不去。"},
                    {"id": "xi", "label": "分兵袭河东，断其归路", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "cao_main", "delta": -9000},
                         {"type": "supply", "faction": "cao", "delta": -200},
                         {"type": "morale", "faction": "cao", "delta": -8},
                         {"type": "morale", "faction": "ma", "delta": 4},
                     ],
                     "reply": "你分出一万骑，绕过渭南直扑河东。曹操第一次回头看了 —— "
                              "他身后的路，比面前难走。"},
                ],
            },
        ],
    },
    "ready": 1,
    "ai": {
        "factions": {"cao": {"进取": 0.60, "性情": 0.30, "劫粮": 0.55}},
    },
}

# 韩遂与马超并坐帐中，潼关的决断本来就是两个人一起做的（急攻、请和、交语、决战），
# 所以两份镜像剧本同源。用 deepcopy 而不是直接引用：以后单独改一边，不会顺手改掉另一边。
TONGGUAN["mirror"]["han"] = copy.deepcopy(TONGGUAN["mirror"]["ma"])


# ============================================================
# 合肥（215）：执孙权
# ============================================================
# 轴：十万打七千，可这座城从来没被攻下来过。
# 史书给你的四件事：直抵城下、被八百冲阵、顿兵十余日、逍遥津断后。
# 每一件都不是"打不过"，是"不该这样打"。
HEFEI = {
    "roles": [
        {"faction": "wei", "fate": "胜", "stance": "守",
         "difficulty": "难",
         "why": "七千对十万，城是曹操亲手加固的、教令是封好的 —— 但七千对十万，容错只有一次",
         "brief": "七千人守合肥，对面十万。你手里有一封封好的教令，"
                  "上面写着：贼至乃发。"},
        {"faction": "wu", "fate": "败", "stance": "攻",
         "difficulty": "易",
         "why": "七千孤城、援军从寿春来还慢 —— 江东攻城向来不利索，这一次是最好的一次机会",
         "brief": "十万大军，江东精锐尽出。城里有七千人 —— 可这座城，你父亲那一辈就没打下来过。"},
    ],
    "mirror": {
        "wu": [
            {
                "id": "m_mijiao", "turn": 1, "title": "合肥城下",
                "text": "十万大军抵合肥。斥候报：城中不过七千，张辽、李典、乐进皆在。",
                "options": [
                    {"id": "zhidi", "label": "大军直抵城下，一鼓作气", "historical": True,
                     "effects": [
                         {"type": "morale", "faction": "wu", "delta": -4},
                         {"type": "troops", "army": "sun_main", "delta": -3000},
                         {"type": "flag", "name": "zhidi"},
                     ],
                     "reply": "十万人的营寨从逍遥津一直排到城下。城里的七千人没有开城，"
                              "也没有逃 —— 他们在等天亮。"},
                    {"id": "tan", "label": "先遣轻骑探其虚实", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "wu", "delta": 2},
                         {"type": "flag", "name": "tanlu"},
                     ],
                     "reply": "斥候回报：城里只有七千，但张辽、李典、乐进都在，"
                              "而且城头的鼓，一夜没停。"},
                    {"id": "duanliang", "label": "围城不攻，先断其粮道", "historical": False,
                     "effects": [
                         {"type": "supply", "faction": "wei", "delta": -80},
                         {"type": "route", "faction": "wei", "delta": -0.25},
                         {"type": "morale", "faction": "wu", "delta": 3},
                         {"type": "flag", "name": "duanliang"},
                     ],
                     "reply": "你不攻。粮车一辆一辆被截在寿春道上 —— "
                              "七千人守得住城，守不住肚子。"},
                ],
            },
            {
                "id": "m_xuanfeng", "turn": 2, "title": "八百冲阵",
                "text": "天未亮，城门忽开。张辽率八百人直冲中军，喊的是你的名字。",
                "options": [
                    {"id": "jing", "label": "中军未动，被其直冲麾盖", "historical": True,
                     "effects": [
                         {"type": "troops", "army": "sun_main", "delta": -9000},
                         {"type": "troops", "army": "ling_tong", "delta": -1200},
                         {"type": "morale", "faction": "wu", "delta": -20},
                         {"type": "morale", "faction": "wei", "delta": 16},
                     ],
                     "reply": "八百人冲到你麾盖之下。你退上一座小丘，亲兵用长戟围成圈 —— "
                              "十万人看着你被八百人逼到高处。"},
                    {"id": "liangyi", "label": "中军不动，两翼包抄", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "zhang_liao", "delta": -1500},
                         {"type": "morale", "faction": "wei", "delta": -8},
                         {"type": "morale", "faction": "wu", "delta": 6},
                     ],
                     "reply": "八百人冲进来，没有冲乱中军。两翼合拢的时候，"
                              "只跑回去几十个 —— 张辽是其中之一。"},
                    {"id": "houtu", "label": "后撤立营，避其锋", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "wu", "delta": -6},
                         {"type": "troops", "army": "sun_main", "delta": -1500},
                         {"type": "flag", "name": "houtu"},
                     ],
                     "reply": "你把大营往后挪了五里。张辽的八百人冲了个空 —— "
                              "但你的士气，也泄了一半。"},
                ],
            },
            {
                "id": "m_weicheng", "turn": 4, "title": "围城十余日",
                "text": "围城已十余日，城不下。军中暑热，病者日多。",
                "options": [
                    {"id": "dun", "label": "顿兵城下，士卒疲疫", "historical": True,
                     "effects": [
                         {"type": "troops", "army": "sun_main", "delta": -12000},
                         # 史书上孙权是「顿兵十余日，士卒疲疫」然后退兵的 —— 围城的
                         # 代价主要落在士气上，不是死在城下。这一条 -10 太轻：执孙权
                         # 照史书走，士气还剩 12 分，十回合期满按实力值一比，
                         # 十万对七千永远是孙权赢 —— 于是「照抄史书」反而赢了这一仗，
                         # 「避覆辙」那一项就成了空话。加到 -18，史书这条路才真的走向史书的结局。
                         {"type": "morale", "faction": "wu", "delta": -18},
                         {"type": "morale", "faction": "wei", "delta": 4},
                     ],
                     "reply": "第十三天，营里开始死人。不是战死的 —— "
                              "是热死的、病死的。合肥的城头，还是那面旗。"},
                    {"id": "lue", "label": "分兵掠其属县，断合肥粮", "historical": False,
                     "effects": [
                         {"type": "supply", "faction": "wei", "delta": -120},
                         {"type": "route", "faction": "wei", "delta": -0.30},
                         {"type": "troops", "army": "sun_main", "delta": -3000},
                     ],
                     "reply": "你不攻合肥，去攻它身后。属县一个个降了 —— "
                              "城里的七千人，开始数着米下锅。"},
                    {"id": "che", "label": "撤围还师，保全兵力", "historical": False,
                     "effects": [
                         {"type": "morale", "faction": "wu", "delta": -4},
                         {"type": "supply", "faction": "wu", "delta": 60},
                         {"type": "flag", "name": "chewei"},
                     ],
                     "reply": "你撤了。十万人来，十万人走，合肥的城头旗子没换。"},
                ],
            },
            {
                "id": "m_xiaoyao", "turn": 6, "title": "逍遥津",
                "text": "大军班师，渡逍遥津。张辽率步骑追至津北。",
                "options": [
                    {"id": "qing", "label": "轻骑断后，身自当之", "historical": True,
                     "effects": [
                         {"type": "troops", "army": "sun_main", "delta": -6000},
                         {"type": "troops", "army": "ling_tong", "delta": -2200},
                         {"type": "morale", "faction": "wu", "delta": -18},
                     ],
                     "reply": "桥板被拆了一截。你的马退了三步，才跃过去 —— "
                              "凌统的三百人，没有一个回来。"},
                    {"id": "jing", "label": "精兵殿后，大军先渡", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "sun_main", "delta": -2500},
                         {"type": "troops", "army": "ling_tong", "delta": -800},
                         {"type": "morale", "faction": "wu", "delta": -4},
                     ],
                     "reply": "精兵列在桥头，大军一队一队过河。张辽追到津边，"
                              "看了一眼那座桥，停了。"},
                    {"id": "ye", "label": "连夜渡河，弃其辎重", "historical": False,
                     "effects": [
                         {"type": "troops", "army": "sun_main", "delta": -1000},
                         {"type": "supply", "faction": "wu", "delta": -100},
                         {"type": "morale", "faction": "wu", "delta": -6},
                         {"type": "flag", "name": "yedu"},
                     ],
                     "reply": "辎重丢了一路。人过来了，旗也过来了 —— "
                              "只是这一夜之后，江东的兵再提起合肥，都要沉默一下。"},
                ],
            },
        ],
    },
    "ready": 1,
    "ai": {
        "factions": {"wei": {"进取": 0.50, "性情": 0.35, "劫粮": 0.30}},
        "守拙": [
            {"faction": "wei", "forbid": "攻城", "至回合": 2,
             "why": "张辽手里只有七千，先守住合肥。教令上写得明白：贼至乃发。"},
        ],
    },
}


# ============================================================
# 汉中（219）：执曹操
# ============================================================
# 轴：守汉中。你的兵比刘备多，可汉中的粮要从长安翻山运来。
# 史书给你的三件事：分兵定军山、夏侯渊守鹿角、鸡肋退兵。
# 第一件把夏侯渊送到了黄忠刀下，第三件把汉中送给了刘备。
HANZHONG = {
    "roles": [
        {"faction": "liu", "fate": "胜", "stance": "攻",
         "difficulty": "难",
         "why": "益州全力才凑出这支兵，粮要从成都翻山运到定军山（男子当运、女子当运）—— 时间不在你这边",
         "brief": "你带五万五千人进汉中。曹操有八万在后方，可他的粮要从长安翻山来 —— "
                  "这一仗比的不是兵，是谁先饿。"},
        {"faction": "cao", "fate": "败", "stance": "守",
         "difficulty": "中",
         "why": "兵多、守的是阳平天险，可粮从长安翻秦岭一天一天在亏 —— 鸡肋就是这个意思",
         "brief": "汉中在你手里，可守它的兵分在三处。夏侯渊在阳平，张郃在马鸣阁，"
                  "徐晃在下辨 —— 刘备等的就是你把他们分开。"},
    ],
    "mirror": {
        "cao": [
            {"id": "m_nandu", "turn": 2, "title": "南渡沔水",
             "text": "刘备南渡沔水，营于定军山。夏侯渊请分兵守山。",
             "options": [
                 {"id": "fenbing", "label": "令夏侯渊分兵守定军山", "historical": True,
                  "effects": [{"type": "morale", "faction": "cao", "delta": -4},
                              {"type": "flag", "name": "fenbing"}],
                  "reply": "渊分兵一半去守定军山，鹿角立在外围。刘备的兵在山上看着，不动 —— "
                           "他在等你的兵分完。"},
                 {"id": "hebing", "label": "召夏侯渊还阳平，诸军合势", "historical": False,
                  "effects": [{"type": "morale", "faction": "cao", "delta": 5},
                              {"type": "flag", "name": "hebing"}],
                  "reply": "你把夏侯渊叫回阳平关。定军山空了 —— 刘备占了一座空山，"
                           "可他找不到可以各个击破的那一半。"},
                 {"id": "che", "label": "移汉中军民北撤，弃定军山", "historical": False,
                  "effects": [{"type": "city", "city": "dingjun", "faction": "liu"},
                              {"type": "supply", "faction": "cao", "delta": 100},
                              {"type": "morale", "faction": "cao", "delta": -2}],
                  "reply": "定军山让了，百姓往北走。阳平关的墙更厚，可汉中的门，也就开了一半。"},
             ]},
            {"id": "m_dingjun", "turn": 5, "title": "定军山",
             "text": "黄忠鼓噪而下，直取夏侯渊营。",
             "options": [
                 {"id": "yuan", "label": "夏侯渊自守鹿角，分兵救张郃", "historical": True,
                  "requires": {"flag": "fenbing", "why": "渊未分兵守山，此时不在定军山"},
                  "effects": [{"type": "troops", "army": "xiahou_yuan", "delta": -24000},
                              {"type": "state", "army": "xiahou_yuan", "state": "溃散",
                               "why": "夏侯渊阵亡"},
                              {"type": "morale", "faction": "cao", "delta": -20},
                              {"type": "city", "city": "dingjun", "faction": "liu"}],
                  "reply": "夏侯渊带四百人去补鹿角。黄忠从高处冲下来 —— "
                           "汉中的守将，当场没了。"},
                 {"id": "zhanghe", "label": "令张郃先登，夏侯渊居后", "historical": False,
                  "effects": [{"type": "troops", "army": "zhang_he", "delta": -5000},
                              {"type": "troops", "army": "liu_main", "delta": -4000},
                              {"type": "morale", "faction": "cao", "delta": 2}],
                  "reply": "张郃顶在前面。定军山没丢，张郃折了五千 —— "
                           "可夏侯渊还活着，这一仗就还有得打。"},
                 {"id": "ye", "label": "夜袭刘备营", "historical": False,
                  "effects": [{"type": "troops", "army": "liu_main", "delta": -8000},
                              {"type": "troops", "army": "huang_zhong", "delta": -3000},
                              {"type": "morale", "faction": "cao", "delta": 6},
                              {"type": "morale", "faction": "liu", "delta": -6}],
                  "reply": "夜里劫营，火光烧了半个山头。刘备退了三里 —— "
                           "他第一次发现，这座山不是他一个人的。"},
             ]},
            {"id": "m_jilei", "turn": 8, "title": "鸡肋",
             "text": "军中口令是「鸡肋」。杨修说：食之无肉，弃之有味，公欲还矣。",
             "options": [
                 {"id": "tui", "label": "弃汉中，还军长安", "historical": True,
                  "effects": [{"type": "city", "city": "nanzheng", "faction": "liu"},
                              {"type": "troops", "army": "cao_main", "delta": -5000},
                              {"type": "morale", "faction": "cao", "delta": -10}],
                  "reply": "你退了。汉中留给了刘备 —— 他等这一天，等了两年。"},
                 {"id": "shou", "label": "坚守汉中，不退", "historical": False,
                  "effects": [{"type": "supply", "faction": "cao", "delta": -400},
                              {"type": "morale", "faction": "cao", "delta": 4},
                              {"type": "flag", "name": "shouhanzhong"}],
                  "reply": "你留下了。汉中的粮道从长安翻山而来，一天比一天长 —— "
                           "但城还在你手里。"},
                 {"id": "fan", "label": "反攻，趁刘备立足未稳", "historical": False,
                  "effects": [{"type": "troops", "army": "liu_main", "delta": -10000},
                              {"type": "morale", "faction": "liu", "delta": -8},
                              {"type": "morale", "faction": "cao", "delta": 5},
                              {"type": "supply", "faction": "cao", "delta": -200}],
                  "reply": "你回头咬了一口。刘备退到沔阳 —— 汉中的归属，"
                           "又要重新写一遍。"},
             ]},
        ],
    },
    "ready": 1,
    "ai": {"factions": {"liu": {"进取": 0.58, "性情": 0.30, "劫粮": 0.45}},
           "守拙": [{"faction": "liu", "forbid": "攻城", "至回合": 6,
                     "why": "刘备先争定军山、阳平诸险，逐点推进，不肯越过诸险直扑南郑。"}]},
}


# ============================================================
# 夷陵（222）：执刘备
# ============================================================
# 轴：峡口。你的兵比陆逊多，可七万人塞在一条峡谷里，展不开。
# 史书给你的三件事：怒而进兵、移营避暑、连营七百里。
# 每一件都是为了"让七万人住得下"，最后让一把火烧得连营。
YILING = {
    "roles": [
        {"faction": "wu", "fate": "胜", "stance": "守",
         "difficulty": "易",
         "why": "峡口只有那么宽，水军在你这边，补给走江东本境 —— 以逸待劳，等一个夏天就行",
         "brief": "五万人守峡口。你不必赢，只要他不进来 —— 然后等一个夏天。"},
        {"faction": "shu", "fate": "败", "stance": "攻",
         "difficulty": "难",
         "why": "七万孤军深入七百里，营垒沿山一线拉开，江面不在你手里，暑热和补给都在对面",
         "brief": "七万人为关羽报仇。可峡口只有那么宽，你的兵越多，"
                  "营垒就拉得越长 —— 陆逊等的就是那条长线。"},
    ],
    "mirror": {
        "shu": [
            {"id": "m_zhujiang", "turn": 3, "title": "诸将请战",
             "text": "诸将皆请急战。陆逊闭营不出，诸将以为怯。",
             "options": [
                 {"id": "nu", "label": "怒而进兵，直取夷陵", "historical": True,
                  "effects": [{"type": "morale", "faction": "shu", "delta": -4},
                              {"type": "troops", "army": "liu_main", "delta": -6000},
                              {"type": "flag", "name": "maojin"}],
                  "reply": "七万人沿江而下。陆逊还是不出 —— 他退了一段，"
                           "把峡口让得更窄。"},
                 {"id": "huan", "label": "分兵守峡口，主力休整", "historical": False,
                  "effects": [{"type": "morale", "faction": "shu", "delta": 4},
                              {"type": "supply", "faction": "shu", "delta": 100}],
                  "reply": "你把前锋收回来，让兵歇一旬。诸将不服 —— "
                           "可你记得，关羽就是急死的。"},
                 {"id": "shuilu", "label": "水陆并进，两岸夹击", "historical": False,
                  "effects": [{"type": "troops", "army": "lu_xun", "delta": -3000},
                              {"type": "morale", "faction": "shu", "delta": 3},
                              {"type": "flag", "name": "shuilu"}],
                  "reply": "水军上岸，步骑沿江。陆逊第一次退了十里 —— "
                           "但也第一次看清了你的船。"},
             ]},
            {"id": "m_kushu", "turn": 5, "title": "酷暑",
             "text": "六月，江边暑热，士卒多病。诸将请移营林间。",
             "options": [
                 {"id": "yilin", "label": "移营林间避暑，连营七百里", "historical": True,
                  "effects": [{"type": "morale", "faction": "shu", "delta": -2},
                              {"type": "flag", "name": "lianying"}],
                  "reply": "营寨从猇亭一直排到马鞍山，七百里。兵是凉快了 —— "
                           "可每一座营，都挨着一片林子。"},
                 {"id": "tui", "label": "退守秭归，待秋再战", "historical": False,
                  "effects": [{"type": "troops", "army": "liu_main", "delta": -2000},
                              {"type": "morale", "faction": "shu", "delta": -4},
                              {"type": "supply", "faction": "shu", "delta": 150},
                              {"type": "flag", "name": "tuibing"}],
                  "reply": "你退到秭归。暑热过去了，可陆逊也把防线修好了 —— "
                           "这一仗要打到明年。"},
                 {"id": "xiangge", "label": "轮换休整，营垒相隔", "historical": False,
                  "effects": [{"type": "morale", "faction": "shu", "delta": 5},
                              {"type": "flag", "name": "xiangge"}],
                  "reply": "营与营之间空出三十步，火就算烧起来，也连不成片。"
                           "诸将说这样守不住 —— 可你也从来没打算只守。"},
             ]},
            {"id": "m_huo", "turn": 6, "title": "火",
             "text": "夜半，江南岸火起，风助火势，直扑连营。",
             "options": [
                 {"id": "lian", "label": "连营火起，各营不能相救", "historical": True,
                  "requires": {"flag": "lianying", "why": "营垒相隔，火连不成片"},
                  "effects": [{"type": "troops", "army": "liu_main", "delta": -38000},
                              {"type": "state", "army": "liu_main", "state": "溃散",
                               "why": "连营俱焚，大军溃散"},
                              {"type": "troops", "army": "wu_ban", "delta": -8000},
                              {"type": "troops", "army": "sha_moke", "delta": -5000},
                              {"type": "morale", "faction": "shu", "delta": -30}],
                  "reply": "火从第一座营烧到第七百里。七万人，是被自己的营寨困住的。"},
                 {"id": "jiu", "label": "分营救火，且战且退", "historical": False,
                  "effects": [{"type": "troops", "army": "liu_main", "delta": -12000},
                              {"type": "morale", "faction": "shu", "delta": -10}],
                  "reply": "你亲自督兵救火。烧了三十座营，退到马鞍山 —— "
                           "七万人还剩五万，可这一仗已经输了半边。"},
                 {"id": "yu", "label": "预置水军，火起则退", "historical": False,
                  "requires": {"flag": "xiangge", "why": "营垒未隔，退无可退"},
                  "effects": [{"type": "troops", "army": "liu_main", "delta": -5000},
                              {"type": "morale", "faction": "shu", "delta": -3}],
                  "reply": "火起的时候，船已经停在江边。两万人上了船 —— "
                           "陆逊追到江岸，看着你走了。"},
             ]},
        ],
    },
    "ready": 1,
    "ai": {"factions": {"wu": {"进取": 0.55, "性情": 0.25, "劫粮": 0.50}}},
}


# ============================================================
# 街亭（228）：执张郃
# ============================================================
# 轴：你是进攻方，可这仗不是"冲上去"。马谡把营扎在山上，
# 山上有水吗？没有。史书给你的三件事：急趋、断汲道、追。
# 三件都做对了，所以这一方在史书里是赢的 —— 照史书走，就是正解。
JIETING = {
    "roles": [
        {"faction": "shu", "fate": "败", "stance": "守",
         "difficulty": "难",
         "why": "两万五对五万，对面是张郃的骑兵，你的任务只是让他展不开 —— 一个错就没有第二个",
         "brief": "两万五千人守街亭，对面五万。你要做的是让他展不开 —— "
                  "可他偏偏是张郃。"},
        {"faction": "wei", "fate": "胜", "stance": "攻",
         "difficulty": "易",
         "why": "五万对两万五，骑兵急行、路在你这边 —— 赶到就是赢",
         "brief": "五万人从陈仓来，街亭在两百里外。马谡已经先到了 —— "
                  "问题是他把营扎在了哪里。"},
    ],
    "mirror": {
        "wei": [
            {"id": "m_chujing", "turn": 1, "title": "出陈仓",
             "text": "街亭急报：蜀军已至。诸将请急趋，也有人请待郭淮会师。",
             "options": [
                 {"id": "ji", "label": "急趋街亭，昼夜兼行", "historical": True,
                  "effects": [{"type": "move", "army": "zhang_he", "city": "lueyang"},
                              {"type": "troops", "army": "zhang_he", "delta": -500},
                              {"type": "morale", "faction": "wei", "delta": 5},
                              {"type": "flag", "name": "jiqu"}],
                  "reply": "五万人昼夜兼行，两百里走了五天。到略阳的时候，"
                           "马谡的营已经在山上了。"},
                 {"id": "wen", "label": "稳步而进，先据略阳", "historical": False,
                  "effects": [{"type": "move", "army": "zhang_he", "city": "lueyang"},
                              {"type": "morale", "faction": "wei", "delta": 2}],
                  "reply": "你按着辎重走。到略阳时，蜀军的营垒已经立好了 —— "
                           "可你的兵也歇足了。"},
                 {"id": "dai", "label": "待郭淮会师，合兵而后进", "historical": False,
                  "effects": [{"type": "move", "army": "zhang_he", "city": "lueyang"},
                              {"type": "move", "army": "guo_huai", "city": "lueyang"},
                              {"type": "morale", "faction": "wei", "delta": 3},
                              {"type": "supply", "faction": "wei", "delta": -80}],
                  "reply": "郭淮的八千人到了略阳。五万八对两万五 —— "
                           "可马谡也多了一旬的时间。"},
             ]},
            {"id": "m_jieting", "turn": 3, "title": "街亭",
             "text": "蜀军屯于南山，不在当道。诸将请攻。",
             "options": [
                 {"id": "duanshui", "label": "断其汲道，围而不攻", "historical": True,
                  "effects": [{"type": "morale", "faction": "shu", "delta": -20},
                              {"type": "troops", "army": "ma_su", "delta": -3000},
                              {"type": "flag", "name": "duanshui"}],
                  "reply": "你把山围了，把水断了。第三天，山上开始有人往下跑。"},
                 {"id": "gong", "label": "强攻营垒，一鼓而下", "historical": False,
                  "effects": [{"type": "troops", "army": "ma_su", "delta": -4000},
                              {"type": "troops", "army": "zhang_he", "delta": -3000},
                              {"type": "morale", "faction": "shu", "delta": 2}],
                  "reply": "仰攻。山上滚木擂石下来，你折了三千 —— "
                           "可蜀军的营盘也松了。"},
                 {"id": "rao", "label": "绕道断其粮", "historical": False,
                  "effects": [{"type": "supply", "faction": "shu", "delta": -200},
                              {"type": "route", "faction": "shu", "delta": -0.30}],
                  "reply": "你绕到祁山道上，烧了三十车粮。山上的兵，"
                           "从今天起要数着米吃。"},
             ]},
            {"id": "m_zhui", "turn": 6, "title": "追击",
             "text": "蜀军溃散，弃甲而走。诸将请追。",
             "options": [
                 {"id": "zhui", "label": "追至，大破之", "historical": True,
                  "effects": [{"type": "troops", "army": "ma_su", "delta": -8000},
                              {"type": "morale", "faction": "shu", "delta": -15},
                              {"type": "troops", "army": "gao_xiang", "delta": -4000}],
                  "reply": "你追了三十里。马谡的兵散在山道上，收都收不拢。"},
                 {"id": "shou", "label": "取街亭而止，不追", "historical": False,
                  "effects": [{"type": "morale", "faction": "shu", "delta": -8},
                              {"type": "morale", "faction": "wei", "delta": 3}],
                  "reply": "你停在街亭。陇道断了 —— 诸葛亮的主力，"
                           "从此回不了汉中。"},
                 {"id": "lie", "label": "分兵取列柳城", "historical": False,
                  "effects": [{"type": "troops", "army": "gao_xiang", "delta": -5000},
                              {"type": "city", "city": "lieliucheng", "faction": "wei"}],
                  "reply": "列柳城也拿下了。高翔的六千人，只跑出去一千。"},
             ]},
        ],
    },
    "ready": 1,
    "ai": {"factions": {"shu": {"进取": 0.35, "性情": 0.30, "劫粮": 0.30}}},
}


# ============================================================
# 五丈原（234）：执司马懿
# ============================================================
# 轴：你只要不出战，就赢了。诸葛亮比谁都清楚这一点，
# 所以他送女人衣服、催东线、屯田 —— 全是为了让你动。
# 史书给你的三件事：抢北原、受巾帼不出、不为东线所动。三件都对。
WUZHANGYUAN = {
    "roles": [
        {"faction": "shu", "fate": "败", "stance": "攻",
         "difficulty": "难",
         "why": "十万对二十万，粮运翻秦岭只够一百天，对面又打定主意不出战 —— 破不了僵局就是输",
         "brief": "十万人出斜谷，粮只够一百天。司马懿不出来 —— "
                  "你要么让他出来，要么在粮尽之前想别的办法。"},
        {"faction": "wei", "fate": "胜", "stance": "守",
         "difficulty": "易",
         "why": "二十万对十万，粮从关中平原运来，比对面长十倍 —— 不出战，就是赢",
         "brief": "二十万人守渭南，粮从长安来。你不需要赢，只需要不出战 —— "
                  "可他会想尽办法让你觉得，不出战是耻辱。"},
    ],
    "mirror": {
        "wei": [
            {"id": "m_beiyuan", "turn": 1, "title": "北原",
             "text": "诸葛亮出斜谷，趋渭南。郭淮说：若跨渭登原，隔绝陇道，摇荡民夷，非国之利。",
             "options": [
                 {"id": "zhan", "label": "令郭淮急占北原", "historical": True,
                  "effects": [{"type": "morale", "faction": "wei", "delta": 4},
                              {"type": "route", "faction": "shu", "delta": -0.20},
                              {"type": "flag", "name": "beiyuan"}],
                  "reply": "郭淮占了北原。蜀军的粮道，从这一刻起就多了一道弯。"},
                 {"id": "bu", "label": "不分兵，集中渭南", "historical": False,
                  "effects": [{"type": "morale", "faction": "wei", "delta": -2}],
                  "reply": "你没分兵。渭南的营更厚了 —— 可北原上，"
                           "蜀军的旗子第二天就立了起来。"},
                 {"id": "xi", "label": "夜袭斜谷，断其粮", "historical": False,
                  "effects": [{"type": "troops", "army": "wang_ping", "delta": -5000},
                              {"type": "supply", "faction": "shu", "delta": -150}],
                  "reply": "夜袭斜谷，烧了蜀军一批粮车。诸葛亮第一次把中军往后挪了挪。"},
             ]},
            {"id": "m_tiao", "turn": 4, "title": "诸葛挑战",
             "text": "诸葛亮遣使送巾帼妇人之服。诸将怒，请战。",
             "options": [
                 {"id": "jian", "label": "坚壁不出，受其巾帼", "historical": True,
                  "effects": [{"type": "morale", "faction": "wei", "delta": -6},
                              {"type": "morale", "faction": "shu", "delta": 8},
                              {"type": "flag", "name": "jianbi"}],
                  "reply": "你收下了那套衣服，还问来使：诸葛公起居如何，食几何？"
                           "诸将气得发抖 —— 可营门没开。"},
                 {"id": "chu", "label": "出战，以雪此辱", "historical": False,
                  "effects": [{"type": "troops", "army": "si_ma_yi", "delta": -15000},
                              {"type": "morale", "faction": "wei", "delta": -10},
                              {"type": "morale", "faction": "shu", "delta": 6}],
                  "reply": "你出营列阵。蜀军等的就是这一刻 —— 一仗下来，"
                           "渭南的营往后缩了五里。"},
                 {"id": "ye", "label": "夜袭蜀营，以攻代守", "historical": False,
                  "effects": [{"type": "troops", "army": "zhuge_liang", "delta": -6000},
                              {"type": "morale", "faction": "wei", "delta": 5},
                              {"type": "morale", "faction": "shu", "delta": -4}],
                  "reply": "夜里劫营，烧了几座寨。诸葛亮没有追 —— "
                           "他退了一里，把营扎得更紧。"},
             ]},
            {"id": "m_dong", "turn": 8, "title": "东线",
             "text": "诸葛亮遣使约孙权同时举兵。东线告急，诸将请分兵。",
             "options": [
                 {"id": "bu", "label": "不为所动，专意西线", "historical": True,
                  "effects": [{"type": "morale", "faction": "wei", "delta": 3},
                              {"type": "flag", "name": "budong"}],
                  "reply": "东线的信你看了一遍，放在案上。西线这二十万人，一个也没动。"},
                 {"id": "fen", "label": "分兵救东线", "historical": False,
                  "effects": [{"type": "morale", "faction": "shu", "delta": 4},
                              {"type": "troops", "army": "si_ma_yi", "delta": -5000}],
                  "reply": "你分了三万人东去。诸葛亮在五丈原上，"
                           "第一次看见渭南的营薄了一层。"},
                 {"id": "chen", "label": "趁虚袭五丈原", "historical": False,
                  "effects": [{"type": "troops", "army": "zhuge_liang", "delta": -8000},
                              {"type": "morale", "faction": "shu", "delta": -6},
                              {"type": "morale", "faction": "wei", "delta": 5}],
                  "reply": "你趁蜀军东调，反手打了他一下。诸葛亮退守五丈原 —— "
                           "可他还是没走。"},
             ]},
        ],
    },
    "ready": 1,
    "ai": {"factions": {"shu": {"进取": 0.40, "性情": 0.25, "劫粮": 0.55}}},
}


# ============================================================
# 襄樊（219）：执曹操 / 执孙权
# ============================================================
# 三方。关羽攻樊城，曹操守，孙权在旁边等。
# 曹操的史书路线是赢的（联孙权、徐晃解围），孙权的也是（白衣渡江）。
# 所以这两份镜像不写"避覆辙"，写"你走对了吗"。
XIANGFAN = {
    "roles": [
        {"faction": "liu", "fate": "败", "stance": "攻",
         "difficulty": "中",
         "why": "樊城已城不没者数板、于禁七军尽没，声势在你这边 —— 但江陵公安守备是空的，孙权的信使已经在路上",
         "brief": "你水淹七军，威震华夏。可江陵在你身后，而孙权一直在看。"},
        {"faction": "cao", "fate": "胜", "stance": "守",
         "difficulty": "难",
         "why": "七军尽没、樊城将破、许都已议迁都 —— 你手里能立刻动的只有徐晃那支新兵",
         "brief": "樊城被围，于禁七军尽没。你手里还有徐晃的一万五 —— "
                  "但真正能解围的，是江南那个人。"},
        {"faction": "wu", "fate": "胜", "stance": "攻",
         "difficulty": "易",
         "why": "江陵、公安的守将本就不肯为关羽死战，主力全在樊城 —— 一万人够拿两座空城",
         "brief": "荆州在关羽身后，门是虚掩的。你要的从来不是樊城 —— "
                  "是江陵。"},
    ],
    # 三方局没有"一个胜者"。史书上三家各有所得，所以三家各有一条自己的胜负线：
    #   关羽 —— 他围的是樊城，拿下樊城才算赢（史书没拿下，然后后路被抄）
    #   曹操 —— 他要的是樊城不失（史书达成：徐晃解围）
    #   孙权 —— 他要的是江陵、公安（史书达成：吕蒙白衣渡江）
    # 不写这一段，"胜局"就由引擎按期末实力值判，只有一家拿到 40 分，
    # 另外两家明明完成了史书交给他们的事，结算却写着"未分胜负"。
    "goal": [
        {"faction": "liu", "cities": ["fancheng"], "note": "樊城在手"},
        {"faction": "cao", "cities": ["fancheng"], "note": "樊城不失"},
        {"faction": "wu", "cities": ["jiangling", "gongan"], "note": "江陵、公安在手"},
    ],
    "mirror": {
        "cao": [
            {"id": "m_dashui", "turn": 3, "title": "大水",
             "text": "汉水暴涨，于禁七军屯于低洼。樊城城墙只露出几尺。",
             "options": [
                 {"id": "yan", "label": "七军仍屯低洼，待水退", "historical": True,
                  "effects": [{"type": "troops", "army": "yu_jin", "delta": -36000},
                              {"type": "state", "army": "yu_jin", "state": "溃散",
                               "why": "汉水暴涨，七军尽没"},
                              {"type": "morale", "faction": "cao", "delta": -16},
                              {"type": "troops", "army": "cao_ren", "delta": -3000}],
                  "reply": "一夜之间，七军成了鱼鳖。于禁降了 —— "
                           "樊城只剩曹仁几千人，站在水里。"},
                 {"id": "yi", "label": "急移七军于高地，弃其辎重", "historical": False,
                  "effects": [{"type": "troops", "army": "yu_jin", "delta": -6000},
                              {"type": "supply", "faction": "cao", "delta": -300},
                              {"type": "morale", "faction": "cao", "delta": -2}],
                  "reply": "七军上了高地，辎重全泡在水里。人还在 —— "
                           "三万人，还能打。"},
                 {"id": "che", "label": "撤七军还宛城，只留曹仁守樊", "historical": False,
                  "effects": [{"type": "troops", "army": "yu_jin", "delta": -2000},
                              {"type": "morale", "faction": "cao", "delta": -4},
                              {"type": "flag", "name": "chejun"}],
                  "reply": "七军退回宛城。樊城的兵少了，可水也淹不着了 —— "
                           "关羽拿下一座空城，也没什么可得。"},
             ]},
            {"id": "m_lianwu", "turn": 5, "title": "联孙权",
             "text": "司马懿、蒋济说：孙权不愿关羽得志，可遣使许以江南之地，令其蹑其后。",
             "options": [
                 {"id": "lian", "label": "许孙权以江南，令袭关羽之后", "historical": True,
                  "effects": [{"type": "flag", "name": "sun_xi"},
                              {"type": "city", "city": "jiangling", "faction": "wu"},
                              {"type": "city", "city": "gongan", "faction": "wu"},
                              {"type": "troops", "army": "guan_yu", "delta": -6000},
                              {"type": "morale", "faction": "liu", "delta": -14},
                              {"type": "morale", "faction": "cao", "delta": 8},
                              {"type": "supply", "faction": "cao", "delta": -100}],
                  "reply": "使者往东去了。关羽还在樊城城下 —— "
                           "他不知道，自己的后门已经被人推开。"},
                 {"id": "zi", "label": "自守待变，不求吴", "historical": False,
                  "effects": [{"type": "morale", "faction": "cao", "delta": -2},
                              {"type": "supply", "faction": "cao", "delta": -200}],
                  "reply": "你不求人。樊城自己撑 —— 撑一天是一天。"},
                 {"id": "qiu", "label": "遣使求孙权出兵，许以荆州", "historical": False,
                  "effects": [{"type": "flag", "name": "sun_xi"},
                              {"type": "city", "city": "gongan", "faction": "wu"},
                              {"type": "morale", "faction": "liu", "delta": -6},
                              {"type": "morale", "faction": "cao", "delta": 3}],
                  "reply": "你把荆州许了出去。孙权回信很快 —— 快得像早就在等这封信。"},
             ]},
            {"id": "m_xuhuang", "turn": 7, "title": "徐晃解围",
             "text": "徐晃新兵至，诸将请待。晃曰：贼围堑鹿角十重，吾兵少，当长驱而进。",
             "options": [
                 {"id": "changqu", "label": "长驱直入，解樊城之围", "historical": True,
                  "effects": [{"type": "troops", "army": "guan_yu", "delta": -6000},
                              {"type": "morale", "faction": "liu", "delta": -12},
                              {"type": "morale", "faction": "cao", "delta": 8},
                              {"type": "city", "city": "xiangyang", "faction": "cao"}],
                  "reply": "徐晃一路冲进去，连破十重鹿角。樊城的围，解了。"},
                 {"id": "huan", "label": "缓进，待其自疲", "historical": False,
                  "effects": [{"type": "troops", "army": "guan_yu", "delta": -2000},
                              {"type": "morale", "faction": "cao", "delta": 2}],
                  "reply": "你按兵不动。关羽的粮一天比一天紧 —— "
                           "可樊城也在水里泡着。"},
                 {"id": "ji", "label": "急攻围头，直取关羽本营", "historical": False,
                  "effects": [{"type": "troops", "army": "guan_yu", "delta": -8000},
                              {"type": "morale", "faction": "cao", "delta": 6},
                              {"type": "troops", "army": "cao_ren", "delta": -2000}],
                  "reply": "你直取围头。关羽回身迎战 —— 樊城的围松了，"
                           "可曹仁的兵也快打光了。"},
             ]},
        ],
        "wu": [
            {"id": "m_lukou", "turn": 3, "title": "陆口",
             "text": "关羽围樊城，荆州空虚。吕蒙称病还建业，陆逊代之，致书关羽，辞极卑下。",
             "options": [
                 {"id": "zhuang", "label": "令吕蒙称病，陆逊代任，卑辞骄之", "historical": True,
                  "effects": [{"type": "morale", "faction": "liu", "delta": 4},
                              {"type": "morale", "faction": "wu", "delta": 2},
                              {"type": "flag", "name": "lukou"}],
                  "reply": "陆逊的信写得极谦卑。关羽看完，笑了一声，"
                           "把后方的兵调去了樊城。"},
                 {"id": "qin", "label": "亲督军，直取荆州", "historical": False,
                  "effects": [{"type": "morale", "faction": "wu", "delta": 4},
                              {"type": "morale", "faction": "liu", "delta": -2}],
                  "reply": "你不藏了。江边的战船一字排开 —— 关羽也把后方的兵收了回去。"},
                 {"id": "guan", "label": "观望，待两家两败", "historical": False,
                  "effects": [{"type": "morale", "faction": "wu", "delta": -2},
                              {"type": "supply", "faction": "wu", "delta": 80}],
                  "reply": "你按兵不动。樊城那边打得越久，你的粮就越足 —— "
                           "可荆州的门，也在慢慢关上。"},
             ]},
            {"id": "m_baiyi", "turn": 5, "title": "白衣",
             "text": "关羽尽调后方之兵赴樊城。江陵、公安，只剩糜芳、傅士仁。",
             "options": [
                 {"id": "baiyi", "label": "白衣渡江，袭其后方", "historical": True,
                  "effects": [{"type": "city", "city": "jiangling", "faction": "wu"},
                              {"type": "city", "city": "gongan", "faction": "wu"},
                              {"type": "morale", "faction": "liu", "delta": -20},
                              {"type": "troops", "army": "mi_fang", "delta": -2500},
                              {"type": "troops", "army": "shi_ren", "delta": -1500}],
                  "reply": "商船靠岸，白衣的人下了船。江陵、公安，一座接一座开了门 —— "
                           "关羽的家，没了。"},
                 {"id": "zheng", "label": "正面取江陵，不藏兵", "historical": False,
                  "effects": [{"type": "troops", "army": "lv_meng", "delta": -3000},
                              {"type": "morale", "faction": "liu", "delta": -4}],
                  "reply": "战船靠岸，正面攻城。江陵守了两天 —— "
                           "可这两天，够关羽回师了。"},
                 {"id": "dai", "label": "待关羽回师，半道邀击", "historical": False,
                  "effects": [{"type": "morale", "faction": "wu", "delta": -2},
                              {"type": "morale", "faction": "liu", "delta": 3}],
                  "reply": "你等他从樊城回来。路上打，比城下打省力 —— "
                           "但他也可能不回来。"},
             ]},
            {"id": "m_maicheng", "turn": 7, "title": "麦城",
             "text": "关羽退守麦城，兵少粮尽，遣使请降。",
             "options": [
                 {"id": "qin", "label": "断其归路，擒关羽", "historical": True,
                  "effects": [{"type": "troops", "army": "guan_yu", "delta": -20000},
                              {"type": "state", "army": "guan_yu", "state": "溃散",
                               "why": "归路被断，父子俱没"},
                              {"type": "city", "city": "maicheng", "faction": "wu"},
                              {"type": "city", "city": "weitou", "faction": "wu"},
                              {"type": "morale", "faction": "wu", "delta": 10}],
                  "reply": "潘璋断了他的归路。麦城破了，关羽父子被擒 —— "
                           "荆州，回来了。"},
                 {"id": "fang", "label": "网开一面，纵其西走", "historical": False,
                  "effects": [{"type": "morale", "faction": "wu", "delta": -4},
                              {"type": "morale", "faction": "liu", "delta": 2}],
                  "reply": "你放开西门。关羽往西去了 —— 荆州还是你的，"
                           "可这个人还活着。"},
                 {"id": "quan", "label": "遣使劝降，许其不死", "historical": False,
                  "effects": [{"type": "troops", "army": "guan_yu", "delta": -5000},
                              {"type": "morale", "faction": "liu", "delta": -6}],
                  "reply": "使者去了，回来说：关羽背对着他，一句话也没说。"},
             ]},
        ],
    },
    "ready": 1,
    "ai": {"factions": {"liu": {"进取": 0.70, "性情": 0.35, "劫粮": 0.45}},
           "守拙": [{"faction": "liu", "forbid": "攻城", "至回合": 12,
                     "限攻": ["fancheng", "xiangyang"],
                     "why": "关羽此来只为樊城、襄阳，不曾越过汉水去碰宛城与许都。"}]},
}


# ============================================================
# 灭蜀（263）：执蜀汉 / 执钟会
# ============================================================
# 三方：邓艾走阴平，钟会堵剑阁，蜀汉守。
# 蜀汉的史书路线是亡国（刘禅降），钟会的路线是灭蜀成功。
MIESHU = {
    "roles": [
        {"faction": "wei", "fate": "胜", "stance": "攻",
         "difficulty": "难",
         "why": "七百里无人之地，没有粮道 —— 走到成都就是一个国，走不到就是全军饿死在山里",
         "brief": "三万人从阴平小道走。七百里无人之地，走到成都，就是一个国。"},
        {"faction": "shu", "fate": "败", "stance": "守",
         "difficulty": "难",
         "why": "主力全压在剑阁正面，邓艾却从阴平翻进了腹地 —— 成都空虚，援兵要一个月才到",
         "brief": "剑阁有五万人，邓艾只有三万 —— 可邓艾走的不是剑阁。"},
        {"faction": "zhong", "fate": "胜", "stance": "攻",
         "difficulty": "中",
         "why": "十二万堵在剑阁，姜维五万死守，粮运悬远已经议退 —— 你的胜机不在剑阁，在等邓艾翻过阴平",
         "brief": "十二万大军堵在剑阁，姜维五万人挡在前面。你进不去 —— "
                  "而邓艾已经翻过了阴平。"},
    ],
    "mirror": {
        "shu": [
            # 第 1 回合必须有节点：在地图上看，魏军这一回合还在阴平山道上，
            # 什么也没发生 —— 可史书里这一回合是"姜维退剑阁、阴平无人守"，
            # 蜀汉的败因就写在这里，不是写在江油。空着一个回合，
            # 玩家只能干看着时间走，看不到自己错在哪一步。
            {"id": "m_yinping", "turn": 1, "title": "阴平桥头",
             "text": "姜维退保剑阁，汉中已失。诸将议：阴平桥头，可要分兵？",
             "options": [
                 {"id": "bu", "label": "不以为意，专守剑阁", "historical": True,
                  "effects": [{"type": "morale", "faction": "shu", "delta": -4},
                              {"type": "morale", "army": "deng_ai", "delta": 8},
                              {"type": "flag", "name": "yinping_kong"}],
                  "reply": "「贼不从阴平来。」这句话说了一个月。阴平的桥头，"
                           "守兵不到百人 —— 而山那边，邓艾正在开山。"},
                 {"id": "fenbing", "label": "分兵守阴平桥头", "historical": False,
                  "effects": [{"type": "troops", "army": "ma_miao", "delta": -2000},
                              {"type": "supply", "faction": "shu", "delta": -90},
                              {"type": "morale", "faction": "shu", "delta": 4},
                              {"type": "morale", "army": "deng_ai", "delta": -10},
                              {"type": "flag", "name": "yinping_shou"}],
                  "reply": "两千人上了阴平桥头，滚木礌石堆在崖口。"
                           "山里那支军队，从此每一步都要打。"},
                 {"id": "zhao", "label": "召姜维弃剑阁，还保阴平", "historical": False,
                  "effects": [{"type": "move", "army": "jiang_wei", "city": "yinping"},
                              {"type": "city", "city": "jiange", "faction": "zhong"},
                              {"type": "morale", "faction": "shu", "delta": 5},
                              {"type": "morale", "faction": "zhong", "delta": 8}],
                  "reply": "姜维的五万人从剑阁掉头南下。剑阁一空，钟会的十二万"
                           "当天就进了关 —— 你堵住了一条小路，放进来一条大路。"},
             ]},
            {"id": "m_jiangyou", "turn": 3, "title": "江油",
             "text": "邓艾行无人之地七百里，至江油。守将马邈遣使告急。",
             "options": [
                 {"id": "jiang", "label": "马邈不战而降", "historical": True,
                  "effects": [{"type": "city", "city": "jiangyou", "faction": "wei"},
                              {"type": "troops", "army": "ma_miao", "delta": -5000},
                              {"type": "state", "army": "ma_miao", "state": "溃散",
                               "why": "不战而降"},
                              {"type": "morale", "faction": "shu", "delta": -10},
                              # 邓艾翻山时已经断粮到"凿山通道、粮运将尽"，
                              # 江油的积谷是他活下来的原因（史书：就食于江油）。
                              # 不给他这一口粮，他会比史书早两回合饿散 ——
                              # 于是"照史书走"反而让蜀汉活了下来。
                              {"type": "supply", "faction": "wei", "delta": 130},
                              {"type": "morale", "army": "deng_ai", "delta": 26}],
                  "reply": "江油开了门。邓艾的兵从山上下来，第一次吃上了一顿热饭。"},
                 {"id": "shou", "label": "增兵江油，拒险而守", "historical": False,
                  "effects": [{"type": "troops", "army": "ma_miao", "delta": 3000},
                              {"type": "supply", "faction": "shu", "delta": -100},
                              {"type": "morale", "faction": "shu", "delta": 4}],
                  "reply": "三千人上了江油的城墙。邓艾在山下看了看，"
                           "这一仗没那么快。"},
                 {"id": "fu", "label": "退守涪城，合兵以待", "historical": False,
                  "effects": [{"type": "move", "army": "ma_miao", "city": "fucheng"},
                              {"type": "morale", "faction": "shu", "delta": -2}],
                  "reply": "江油让了，兵退到涪城。城是丢了一座，"
                           "可人还在，路还长。"},
             ]},
            {"id": "m_mianzhu", "turn": 5, "title": "绵竹",
             "text": "诸葛瞻率诸军至绵竹。邓艾遣使劝降，瞻斩其使。",
             "options": [
                 {"id": "zhan", "label": "出战，与邓艾决于绵竹", "historical": True,
                  "effects": [{"type": "troops", "army": "zhuge_zhan", "delta": -15000},
                              {"type": "state", "army": "zhuge_zhan", "state": "溃散",
                               "why": "绵竹失守，诸葛瞻父子死"},
                              {"type": "morale", "faction": "shu", "delta": -18},
                              {"type": "city", "city": "mianzhu", "faction": "wei"},
                              # 破绵竹之后邓艾才真正站到成都门口，军心也是这时候起来的
                              {"type": "morale", "army": "deng_ai", "delta": 14},
                              {"type": "supply", "faction": "wei", "delta": 60}],
                  "reply": "诸葛瞻出城决战。邓艾的兵少，可都是从阴平走过来的 —— "
                           "绵竹破了，成都的门开着。"},
                 {"id": "shou", "label": "据城坚守，不发一兵", "historical": False,
                  "effects": [{"type": "supply", "faction": "shu", "delta": -150},
                              {"type": "morale", "faction": "shu", "delta": 3}],
                  "reply": "你闭城不出。邓艾的兵在城下骂了三天 —— "
                           "他的粮，比你的还少。"},
                 {"id": "tui", "label": "退保成都，聚兵一处", "historical": False,
                  "effects": [{"type": "move", "army": "zhuge_zhan", "city": "chengdu"},
                              {"type": "morale", "faction": "shu", "delta": -6}],
                  "reply": "绵竹让了。成都的兵多了一万五 —— "
                           "可城外的路，也全让开了。"},
             ]},
            {"id": "m_du", "turn": 7, "title": "成都",
             "text": "邓艾至成都城下。后主召群臣议，或请降，或请奔南中。",
             "options": [
                 {"id": "xiang", "label": "开城出降", "historical": True,
                  "effects": [{"type": "city", "city": "chengdu", "faction": "wei"},
                              {"type": "morale", "faction": "shu", "delta": -20},
                              {"type": "flag", "name": "xiang"}],
                  "reply": "你开了城门。剑阁的五万人，从这一刻起成了一支没有国家的军队。"},
                 {"id": "shou", "label": "闭城死守，待姜维回援", "historical": False,
                  "effects": [{"type": "supply", "faction": "shu", "delta": -200},
                              {"type": "morale", "faction": "shu", "delta": 4}],
                  "reply": "城门关了。姜维的使者夜里出城 —— "
                           "只要他回来，这仗就还没完。"},
                 {"id": "zhao", "label": "召姜维回师，弃剑阁", "historical": False,
                  "effects": [{"type": "morale", "faction": "shu", "delta": 6},
                              {"type": "troops", "army": "jiang_wei", "delta": -3000},
                              {"type": "flag", "name": "zhaojiang"}],
                  "reply": "剑阁的兵往回走。邓艾在成都城下，第一次听说背后有动静。"},
             ]},
        ],
        "zhong": [
            # 邓艾那一路的行程必须写在**每一个**视角里，不能只写在正史剧本里。
            # 因为"正史剧本"只有在玩家执邓艾（剧本势力）时才会播；玩家改执钟会，
            # 那一段就没人执行，于是邓艾蹲在涪城饿到溃散 —— 钟会照史书走反而输了。
            # 史书里邓艾翻阴平是既成事实，不管谁在玩，山都在那里。
            {"id": "m_yinping", "turn": 2, "title": "阴平",
             "text": "邓艾请自阴平入，行无人之地七百里，直趋成都。诸将以为悬军无继。",
             "options": [
                 {"id": "xu", "label": "许其行，我以大军牵姜维于剑阁", "historical": True,
                  "effects": [{"type": "move", "army": "deng_ai", "city": "jiangyou"},
                              {"type": "city", "city": "jiangyou", "faction": "wei"},
                              {"type": "supply", "faction": "wei", "delta": 130},
                              {"type": "morale", "army": "deng_ai", "delta": 24},
                              {"type": "morale", "faction": "shu", "delta": -6}],
                  "reply": "邓艾的兵从山上下来，江油的城门开着。你在剑阁关下"
                           "又多攻了一天 —— 这一天，成都那边正在换主人。"},
                 {"id": "lan", "label": "召还邓艾，全军并力于剑阁", "historical": False,
                  "effects": [{"type": "troops", "army": "zhong_hui", "delta": 24000},
                              {"type": "move", "army": "deng_ai", "city": "hanzhong"},
                              {"type": "morale", "faction": "zhong", "delta": 3},
                              {"type": "morale", "faction": "shu", "delta": 4}],
                  "reply": "三万孤军回到汉中，编进你的大营。十二万变十五万 —— "
                           "可阴平那条路，也从此空了。"},
                 {"id": "zhu", "label": "分兵助邓艾，两路并进", "historical": False,
                  "effects": [{"type": "troops", "army": "deng_ai", "delta": 6000},
                              {"type": "morale", "army": "deng_ai", "delta": 10},
                              {"type": "morale", "faction": "wei", "delta": 4},
                              {"type": "troops", "army": "zhong_hui", "delta": -8000}],
                  "reply": "六千人从剑阁关下抽走，往西去了。邓艾走得更稳，"
                           "可你在关前的兵，少了一成。"},
             ]},
            {"id": "m_mianzhu", "turn": 4, "title": "绵竹",
             "text": "邓艾破江油、涪城，至绵竹。诸葛瞻列阵以待。",
             "options": [
                 {"id": "po", "label": "邓艾力战破之，瞻父子死", "historical": True,
                  "effects": [{"type": "city", "city": "fucheng", "faction": "wei"},
                              {"type": "move", "army": "deng_ai", "city": "mianzhu"},
                              {"type": "city", "city": "mianzhu", "faction": "wei"},
                              {"type": "troops", "army": "zhuge_zhan", "delta": -15000},
                              {"type": "state", "army": "zhuge_zhan", "state": "溃散",
                               "why": "绵竹失守，诸葛瞻父子死"},
                              {"type": "morale", "faction": "shu", "delta": -18},
                              {"type": "morale", "army": "deng_ai", "delta": 14},
                              {"type": "supply", "faction": "wei", "delta": 60}],
                  "reply": "绵竹破了。成都的北门大开 —— 而你还在剑阁关下，"
                           "离那座城还有几百里。"},
                 {"id": "yuan", "label": "分兵赴绵竹，替邓艾挡一阵", "historical": False,
                  "effects": [{"type": "troops", "army": "zhong_hui", "delta": -12000},
                              {"type": "morale", "faction": "shu", "delta": 6},
                              {"type": "morale", "faction": "wei", "delta": -4},
                              {"type": "morale", "army": "zhuge_zhan", "delta": 8}],
                  "reply": "一万人往南去了。绵竹城头多了一面旗 —— "
                           "成都缓了一口气，你的关，也松了一道。"},
                 {"id": "guan", "label": "只令邓艾顿兵于绵竹，待我至", "historical": False,
                  "effects": [{"type": "morale", "army": "deng_ai", "delta": -8},
                              {"type": "supply", "faction": "wei", "delta": -80},
                              {"type": "morale", "faction": "shu", "delta": 3},
                              {"type": "flag", "name": "dunmianzhu"}],
                  "reply": "军令送到绵竹：不许进。邓艾在城下按着兵不动 —— "
                           "成都多活几天，他的军心少一截。"},
             ]},
            {"id": "m_jiange", "turn": 3, "title": "剑阁",
             "text": "姜维列营守险，钟会攻之不下，粮道险远，议欲还。",
             "options": [
                 {"id": "gong", "label": "强攻剑阁，不惜代价", "historical": True,
                  "effects": [{"type": "troops", "army": "zhong_hui", "delta": -12000},
                              {"type": "morale", "faction": "zhong", "delta": -6}],
                  "reply": "十二万人攻一座关，攻了一个月。关还在姜维手里。"},
                 {"id": "duan", "label": "断其粮道，围而不攻", "historical": False,
                  "effects": [{"type": "supply", "faction": "shu", "delta": -250},
                              {"type": "route", "faction": "shu", "delta": -0.30}],
                  "reply": "你绕到关后，断了金牛道。姜维的五万人，"
                           "从今天起要数着米守关。"},
                 {"id": "rao", "label": "分兵绕道，与邓艾会于江油", "historical": False,
                  "effects": [{"type": "morale", "faction": "zhong", "delta": 2},
                              {"type": "troops", "army": "deng_ai", "delta": 3000}],
                  "reply": "你分出一支兵，走阴平道去接邓艾。剑阁还在，"
                           "但成都的方向多了一支兵。"},
             ]},
            {"id": "m_zhenggong", "turn": 6, "title": "争功",
             "text": "邓艾已破绵竹，直趋成都。诸将说：邓艾若成功，将军之功居其下。",
             "options": [
                 {"id": "song", "label": "上书言邓艾专断，请槛车征还", "historical": True,
                  "effects": [{"type": "morale", "faction": "zhong", "delta": 4},
                              {"type": "morale", "faction": "wei", "delta": -6},
                              # 史书上邓艾是在成都受的降，钟会这时候还在剑阁。
                              # 受降这一步不写在这里，成都永远不会开城 ——
                              # 灭蜀这一仗就变成"两个人在关下耗到期满"。
                              {"type": "move", "army": "deng_ai", "city": "chengdu"},
                              {"type": "city", "city": "chengdu", "faction": "wei"},
                              {"type": "troops", "army": "liu_shan", "delta": -12000},
                              {"type": "morale", "faction": "shu", "delta": -30},
                              {"type": "flag", "name": "zhenggong"}],
                  "reply": "奏章送往洛阳。邓艾还在成都受降 —— 他不知道，"
                           "身后的绳子已经系好了。"},
                 {"id": "he", "label": "与邓艾合势，共取成都", "historical": False,
                  "effects": [{"type": "troops", "army": "deng_ai", "delta": 8000},
                              {"type": "morale", "faction": "wei", "delta": 4}],
                  "reply": "你分兵给他。两路合势 —— 成都的城下，"
                           "第一次站满了魏军的旗。"},
                 {"id": "tui", "label": "顿兵不进，观望成败", "historical": False,
                  "effects": [{"type": "morale", "faction": "zhong", "delta": -4},
                              {"type": "supply", "faction": "zhong", "delta": 100}],
                  "reply": "你停在剑阁。邓艾成，你有功；邓艾败，你有粮。"},
             ]},
            {"id": "m_shou", "turn": 9, "title": "收",
             "text": "蜀已降。邓艾在成都承制拜官，钟会兵屯涪城。",
             "options": [
                 {"id": "shou", "label": "收邓艾，专其功", "historical": True,
                  "effects": [{"type": "troops", "army": "deng_ai", "delta": -8000},
                              {"type": "morale", "faction": "wei", "delta": -10}],
                  "reply": "槛车从成都出发，邓艾坐在里面。灭蜀的首功，"
                           "从此写在了你的名下。"},
                 {"id": "rang", "label": "让功于邓艾，自还请罪", "historical": False,
                  "effects": [{"type": "morale", "faction": "wei", "delta": 6},
                              {"type": "morale", "faction": "zhong", "delta": -2}],
                  "reply": "你把首功让了出去。洛阳的回信很客气 —— "
                           "客气得让人心里发凉。"},
             ]},
        ],
    },
    "ready": 1,
    "ai": {"factions": {"wei": {"进取": 0.65, "性情": 0.25, "劫粮": 0.35}},
           "守拙": [{"faction": "wei", "forbid": "攻城", "至回合": 4,
                     "why": "邓艾孤军深入，先取江油、涪城就食，不肯顿兵于坚城之下。"}]},
}


PATCH = {"guandu": GUANDU, "chibi": CHIBI, "tongguan": TONGGUAN, "hefei": HEFEI,
         "hanzhong": HANZHONG, "yiling": YILING, "jieting": JIETING,
         "wuzhangyuan": WUZHANGYUAN, "xiangfan": XIANGFAN, "mieshu": MIESHU}


def apply_one(cid: str, patch: dict, verbose: bool = False) -> None:
    p = DATA / f"{cid}.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    rules = d.setdefault("rules", {})
    script = d.setdefault("script", {})

    picks = [{"faction": r["faction"], "fate": r["fate"],
              "stance": r["stance"], "brief": r["brief"],
              # 难度是逐个势力手写的判断，不能按兵力推（见下面的表）：
              # 赤壁曹操二十二万对五万，纸面最易，实际最难 —— 北兵不习水战、
              # 营里已经在咳；襄樊孙权一万六，纸面最弱，实际最易 ——
              # 他要的江陵是空的。兵力推得出强弱，推不出难易。
              "难度": r["difficulty"], "难由": r["why"]}
             for r in patch["roles"]]
    rules["可扮演"] = picks
    # 换到对面去执，第一旬先安营。见 core/game.py: can_attack。
    if patch.get("ready"):
        rules["镜像整备"] = int(patch["ready"])
        rules["镜像整备注"] = (
            f"大军初至，前 {int(patch['ready'])} 旬在途未集 —— "
            "先定方略，再言攻城")

    mirror = patch.get("mirror") or {}
    if mirror:
        script["mirror"] = mirror
    else:
        script.pop("mirror", None)

    # 三方局的"各自赢法"。只有襄樊需要：关羽、曹操、孙权各有各的目标，
    # 引擎那个"总胜者"对任何一方都不公平（见 core/score.py: _goal_of）。
    goal = patch.get("goal")
    if goal:
        rules["胜局目标"] = goal
    else:
        rules.pop("胜局目标", None)

    ai = patch.get("ai") or {}
    if ai:
        sys_cfg = rules.setdefault("AI", {})
        sys_cfg.setdefault("factions", {}).update(ai.get("factions") or {})
        # 守拙：同一势力的旧条目换掉，别家的留着手写的那份。
        added = ai.get("守拙") or []
        keep = [g for g in (sys_cfg.get("守拙") or [])
                if g.get("faction") not in {x.get("faction") for x in added}]
        sys_cfg["守拙"] = keep + added

    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if verbose:
        print(f"  {cid}: 可扮演 {[r['faction'] for r in picks]}，"
              f"镜像 {list(mirror)}，节点 {sum(len(v) for v in mirror.values())}")


if __name__ == "__main__":
    verbose = "-v" in sys.argv
    for cid, patch in PATCH.items():
        apply_one(cid, patch, verbose)
    print(f"写入 {len(PATCH)} 场")

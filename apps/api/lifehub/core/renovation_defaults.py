# -*- coding: utf-8 -*-
"""装修全案默认档案与毛坯刚需新房种子模板（纯静态模板数据，与核心预算公式分离）。"""
from __future__ import annotations

from typing import Any


def default_renovation_profile() -> dict[str, Any]:
    """返回约 75㎡ 毛坯刚需新房的默认装修画像配置。"""
    return {
        "mode": "planning",
        "active_tier": "standard",
        "gross_area_sqm": 75.0,
        "usable_area_sqm": 60.0,
        "layout_label": "两房一厅一卫（毛坯参考）",
        "style_tags": ["现代简约", "原木奶油", "好打理实用主义"],
        "style_notes": (
            "全屋通铺浅暖色柔光砖、大白墙配原木色木门与定制柜体；"
            "不做复杂吊顶与造型背景墙，把预算集中在水电改造、防水防潮、实用收纳与核心舒适家电上。"
        ),
        "living_priorities": [
            "动线顺手与好打理",
            "预留足够收纳柜体",
            "卫生间干湿分离与防臭防潮",
            "全屋预留零火线与网口支持智能家居",
            "控制预算不盲目跟风网红工艺",
        ],
        "family_support_yuan": 0.0,
        "reserve_ratio": 0.10,
        "ref_house_scenario_id": "",
    }


def _default_pitfall_entries() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = [
        {
            "category": "验房与收房",
            "title": "毛坯空鼓、渗漏与门窗气密性签字前验清",
            "pitfall": "草草签收后才发现墙面大面积空鼓、窗框渗水或顶面返潮，物业与开发商互相推诿，只能自己掏钱返工。",
            "strategy": "带空鼓锤、手电筒与靠尺逐墙敲检，重点查卫生间顶面下水管周边、外墙窗框四周及阳台地面坡度；问题逐项拍照登记并限定整改后再签字。",
            "severity": "redline",
            "checked": False,
            "tags": ["收房", "空鼓", "渗漏"],
            "note": "",
        },
        {
            "category": "验房与收房",
            "title": "核对强弱电箱、燃气表与排污管原始定位",
            "pitfall": "未提前核对原始入户总开容量、弱电箱光纤是否通畅以及燃气表位置，后期水电改位受限甚至产生高额燃气改管费。",
            "strategy": "验房时逐一通电测试空气开关与漏保，核对入户电线平方数、弱电箱尺寸和燃气表安装高度，留存水电初始表底照片。",
            "severity": "important",
            "checked": False,
            "tags": ["收房", "强弱电", "燃气"],
            "note": "",
        },
        {
            "category": "格局与设计",
            "title": "承重墙、配重墙与烟道严禁拆改",
            "pitfall": "为了扩大空间盲目敲除阳台配重墙或削薄承重柱、烟道壁，不仅违规被物业叫停罚款，还会破坏结构安全并导致邻里串味。",
            "strategy": "先向物业索取原始结构图，明确红线墙体；敲墙方案报备审批后再动工，任何烟道改造必须保留原烟道截面并加装合格止逆阀。",
            "severity": "redline",
            "checked": False,
            "tags": ["结构安全", "拆改", "报备"],
            "note": "",
        },
        {
            "category": "格局与设计",
            "title": "空调孔位、燃气热水器与排气路径提前统筹",
            "pitfall": "水电做完或封窗后才发现空调铜管穿梁困难、热水器排烟管无法伸出外墙，只能明管走墙破坏美观且多花打孔费。",
            "strategy": "量房阶段同步确认客厅/卧室空调挂机位、室外机位、热水器冷热水口与烟管穿窗孔径，与封窗和水电师傅三方交底。",
            "severity": "important",
            "checked": False,
            "tags": ["空调", "热水器", "规划"],
            "note": "",
        },
        {
            "category": "合同与报价",
            "title": "签清单式闭口合同，锁定增项上限与付款节点",
            "pitfall": "低价引流套餐把墙固、搬运费、保护费、垃圾清运、水电开槽全部漏项，开工后不断加价，结算比预算多出 20%～30%。",
            "strategy": "要求按分项工程量清单报价并注明品牌型号规格，书面约定「非业主主动变更，总价增项不超过 5%」；按水电/泥木/油漆/竣工分期验收付款，留 5%～10% 尾款。",
            "severity": "redline",
            "checked": False,
            "tags": ["闭口合同", "防增项", "付款节点"],
            "note": "",
        },
        {
            "category": "合同与报价",
            "title": "全屋定制分清投影与展开面积，五金见光板写进合同",
            "pitfall": "宣传单价看着低，签单后拉篮、抽屉、铰链、见光板、封板、异形切角与加高费层层叠加，最终总价翻倍。",
            "strategy": "坚持按投影面积明确标配包含的隔板/挂衣杆/抽屉数量及五金品牌，见光板、反弹器、灯带、上楼安装费全部列明单价并封顶。",
            "severity": "redline",
            "checked": False,
            "tags": ["全屋定制", "报价陷阱", "五金"],
            "note": "",
        },
        {
            "category": "水电改造",
            "title": "水电警惕绕线按米计价，大功率回路必须单独走线",
            "pitfall": "施工方追求所谓「横平竖直」故意绕远路、一管只穿一根线拉长米数，或厨房冰箱与普通插座混接导致频繁跳闸。",
            "strategy": "坚持点对点走线或按点位包干，水电前签预算上限；厨房、卫生间、空调、冰箱分别设独立 4㎡/2.5㎡ 回路，冰箱单独一路方便外出不断电。",
            "severity": "redline",
            "checked": False,
            "tags": ["水电", "绕线坑", "回路"],
            "note": "",
        },
        {
            "category": "水电改造",
            "title": "全屋开关预留零火线，客卧预埋网口与路由器点位",
            "pitfall": "传统单火线开关后期换智能开关易出现灯具鬼火闪烁；弱电箱塞在玄关金属柜里导致 Wi-Fi 信号衰减严重。",
            "strategy": "所有开关底盒统一拉零线，客厅电视墙、主卧、次卧书房各预埋超六类网线通回弱电箱，并在客厅中心预留主路由供电与网口位。",
            "severity": "important",
            "checked": False,
            "tags": ["零火线", "智能家居", "弱电"],
            "note": "",
        },
        {
            "category": "防水与泥瓦",
            "title": "厨卫防水做满标准高度并闭水 48 小时，门槛石必做止水墩",
            "pitfall": "防水漏刷墙脚阴角、闭水只试半天或未做门槛石止水墩，入住半年后卫生间门套发黑霉烂、楼下天花板渗水赔偿。",
            "strategy": "淋浴区墙面刷高至 1.8m 以上、非淋浴区至少 30cm，墙刚地柔涂刷两遍；门槛石下方必砌混凝土止水墩并刷防水；蓄水闭水满 48 小时请楼下邻居和物业共同查验签字。",
            "severity": "redline",
            "checked": False,
            "tags": ["防水", "闭水试验", "止水墩"],
            "note": "",
        },
        {
            "category": "防水与泥瓦",
            "title": "全屋瓷砖通铺提前排砖对缝，墙砖按吸水率用合规瓷砖胶",
            "pitfall": "不提前排砖导致走廊或门口出现极窄边条很难看；低吸水率全瓷砖上墙仅用水泥砂浆直接贴，一两年后成片空鼓掉砖。",
            "strategy": "铺贴前让瓦工或砖商出排砖图，确定过门石取消后的通铺基准线；全瓷墙砖必须刷背胶并使用对应 C1/C2 级瓷砖胶薄贴，美缝选与砖面同色系哑光彩砂或聚脲。",
            "severity": "important",
            "checked": False,
            "tags": ["瓷砖通铺", "瓷砖胶", "美缝"],
            "note": "",
        },
        {
            "category": "防水与泥瓦",
            "title": "厨卫烟道止逆阀与深水封防臭地漏一步到位",
            "pitfall": "使用开发商自带廉价塑料止逆阀或普通浅水封地漏，做饭高峰期油烟倒灌，卫生间下水道常年反味生小飞虫。",
            "strategy": "贴砖前更换不锈钢密封止逆阀并在瓷砖开孔处打耐高温密封胶；卫生间淋浴区与洗衣机地漏分别选深水封与硅胶芯防返水款式，预留检修口。",
            "severity": "important",
            "checked": False,
            "tags": ["止逆阀", "防臭地漏", "防潮"],
            "note": "",
        },
        {
            "category": "木工与油漆",
            "title": "轻钢龙骨转角用 L 型整板，腻子干透再刷底漆面漆",
            "pitfall": "石膏板转角直接拼缝、赶工期在腻子未干透时强行上乳胶漆，入住第一个采暖季或回南天就大面积开裂起皮。",
            "strategy": "吊顶转角必须用整张石膏板裁切 L 型防开裂，自攻螺丝点防锈漆；腻子两遍打磨后测含水率达标再刷一底两面，阴雨天宁停工勿抢工。",
            "severity": "tip",
            "checked": False,
            "tags": ["防开裂", "腻子", "乳胶漆"],
            "note": "",
        },
        {
            "category": "全屋定制与门窗",
            "title": "断桥铝封窗核对型材壁厚、玻璃 3C 认证与辅材安装费",
            "pitfall": "报价只算裸窗单价，转角立柱、防水胶、发泡剂、副框、高空吊装费临时加收数千元，甚至以薄壁回收铝冒充国标型材。",
            "strategy": "合同写明新国标原生铝型材壁厚（不低于 1.8mm）、PA66 隔热条、双层钢化中空玻璃带 3C 标、五金品牌及辅材全包明细，安装后现场泼水测排水孔。",
            "severity": "redline",
            "checked": False,
            "tags": ["封窗", "断桥铝", "安装费"],
            "note": "",
        },
        {
            "category": "全屋定制与门窗",
            "title": "板材核验环保等级与封边工艺，橱柜台面做好前挡水与加固",
            "pitfall": "低端颗粒板封边粗糙遇水膨胀、甲醛释放超标；橱柜台面未加垫条或灶具开孔四角未倒圆角，切菜剁骨时直接开裂。",
            "strategy": "柜体板材优先选 ENF/E0 级且带厂家溯源码、PUR 激光封边；石英石台面厚度不低于 15mm，底部加铝合金垫条支撑，台下盆采用钢架托底加固。",
            "severity": "important",
            "checked": False,
            "tags": ["板材环保", "橱柜台面", "封边"],
            "note": "",
        },
        {
            "category": "家具与家电",
            "title": "先定冰箱/洗衣机/洗碗机精确尺寸，再复尺下单定制柜",
            "pitfall": "先按大概尺寸打柜子，结果买回的零嵌冰箱凸出一截、洗衣机门打不开、洗碗机深度差 2cm 塞不进橱柜。",
            "strategy": "水电前先锁定冰箱、洗烘套装、洗碗机、蒸烤箱的型号与安装手册，预留散热缝、电源插头厚度与进排水阀避让空间后再复尺生产柜体。",
            "severity": "redline",
            "checked": False,
            "tags": ["家电预留", "嵌入式", "复尺"],
            "note": "",
        },
        {
            "category": "家具与家电",
            "title": "大件家具核对电梯与门洞尺寸，避开难打理网红材质",
            "pitfall": "直排大沙发或整装床架进不了电梯和入户门只能高价吊装；亮面烤漆、浅色毛绒、深槽长虹玻璃积灰难清洁。",
            "strategy": "下单前量清电梯门宽高、电梯对角线与入户门净宽；沙发床具优先选离地 ≥12cm 便于扫拖机器人进出、耐脏耐磨可拆洗面料。",
            "severity": "tip",
            "checked": False,
            "tags": ["尺寸核对", "好打理", "实用主义"],
            "note": "",
        },
    ]
    return [
        {
            "id": f"pitfall-{idx:02d}",
            "kind": "pitfall",
            "sort_order": idx,
            "payload": item,
        }
        for idx, item in enumerate(items, start=1)
    ]


def _default_wishlist_entries() -> list[dict[str, Any]]:
    # 预算分档设计（贴合 ~75㎡ 毛坯参考）：
    # - minimal：硬装主材 38,000（参考 37,500），家电家具 15,200（参考 15,000），小计 53,200
    # - standard（含 minimal）：硬装主材杂费 67,500（参考 67,500），家电家具软装 25,200（参考 25,000），小计 92,700
    # - optional：品质升级 15,000，full 全量小计 107,700
    items: list[dict[str, Any]] = [
        # --- 极简必做/必买 (minimal) ---
        {
            "name": "基础硬装半包（拆改/水电/防水/泥瓦/墙面乳胶漆）",
            "category": "hard_fit",
            "room": "whole",
            "priority": "minimal",
            "brand_model": "本地口碑工长半包（含辅材：伟星管/国标线/德高防水/立邦漆）",
            "spec_size": "75㎡毛坯基础施工",
            "budget_yuan": 22000.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "按工程量清单签闭口合同，水电先出预估上限；不刷复杂背景墙，墙面大白或浅奶白通刷最省钱耐看。",
            "reference_url": "",
        },
        {
            "name": "全屋柔光地砖、厨卫墙砖与美缝辅料",
            "category": "material",
            "room": "whole",
            "priority": "minimal",
            "brand_model": "广东产一线/二线优等品（750×1500 或 800×800 柔光砖）",
            "spec_size": "地砖约 65㎡ + 厨卫墙砖约 45㎡",
            "budget_yuan": 7500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "800×800 规格比大板砖省铺贴人工费；选哑光浅暖灰色耐脏防滑，同色聚脲或环氧彩砂美缝质感更好。",
            "reference_url": "",
        },
        {
            "name": "基础厨房橱柜、石英石台面与大单槽龙头",
            "category": "material",
            "room": "kitchen",
            "priority": "minimal",
            "brand_model": "本地直营工厂定制（多层实木/ENF 颗粒板 + 15mm 石英石）",
            "spec_size": "地柜约 3.5 延米 + 吊柜 2.5 延米",
            "budget_yuan": 5000.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "水槽选 68-75cm 台下大单槽配抽拉龙头，洗锅不溅水；地柜多做抽屉少做深隔板，备菜区台面按身高抬高至 85cm 左右。",
            "reference_url": "",
        },
        {
            "name": "卫浴基础套件（马桶/花洒/浴室柜/五金/铝扣板浴霸）",
            "category": "material",
            "room": "bathroom",
            "priority": "minimal",
            "brand_model": "国产一线性价比款（虹吸连体马桶 + 恒温花洒 + 80cm 陶瓷一体盆）",
            "spec_size": "单卫标配一套",
            "budget_yuan": 3500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "浴室柜选陶瓷一体盆+墙排/悬空设计不藏污；先预留马桶旁插座，后期可随时升级智能马桶盖。",
            "reference_url": "",
        },
        {
            "name": "厨卫核心家电（烟灶套装 + 燃气热水器 + 十字门冰箱）",
            "category": "appliance",
            "room": "kitchen",
            "priority": "minimal",
            "brand_model": "国补性价比主力款（22m³ 侧吸/顶侧双吸 + 16L 恒温 + 450-500L 零嵌冰箱）",
            "spec_size": "冰箱预留宽 850×深 650×高 1920mm",
            "budget_yuan": 6500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "先定冰箱尺寸再做橱柜与餐边柜；16L 水量伺服燃气热水器足够一厨一卫稳定恒温。",
            "reference_url": "",
        },
        {
            "name": "空调与洗衣机（主卧+客厅基础空调 + 10kg 滚筒洗衣机）",
            "category": "appliance",
            "room": "whole",
            "priority": "minimal",
            "brand_model": "新一级能效挂机（1.5P 主卧 + 2P 客厅/大挂机）+ 10kg 直驱滚筒",
            "spec_size": "洗衣机预留宽 650×深 650×高 880mm",
            "budget_yuan": 5500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "75㎡ 刚需客厅 2P 挂机比柜机省地且性价比高；阳台提前预留叠放烘干机插座与上下水。",
            "reference_url": "",
        },
        {
            "name": "主卧床架与护脊床垫",
            "category": "furniture",
            "room": "master_bed",
            "priority": "minimal",
            "brand_model": "实木排骨架床 + 独立袋装弹簧护脊床垫",
            "spec_size": "1.8m × 2.0m（床底离地 ≥14cm）",
            "budget_yuan": 3200.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "优先选高脚排骨架床，透气防潮且扫地机可直接进床底清扫；床垫务必线下试躺确认软硬度。",
            "reference_url": "",
        },
        # --- 简装完善 (standard) ---
        {
            "name": "全屋定制柜体（玄关鞋柜 + 主卧衣柜 + 阳台家政柜）",
            "category": "material",
            "room": "whole",
            "priority": "standard",
            "brand_model": "本地源头厂 ENF 级板材 + 国产一线阻尼铰链（约 15-17㎡ 投影）",
            "spec_size": "玄关 3㎡ + 主卧衣柜 8㎡ + 餐边/阳台柜 5㎡",
            "budget_yuan": 15000.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "衣柜多留长短挂衣区少做叠衣格，免拉手斜切/反弹器看清增项；玄关柜底部留空 18cm 放常穿鞋，中空区留插座。",
            "reference_url": "",
        },
        {
            "name": "断桥铝封窗与室内实木复合门（2房1卫门 + 窗台石）",
            "category": "material",
            "room": "balcony",
            "priority": "standard",
            "brand_model": "108/110 系列 1.8mm 国标断桥铝双层钢化玻璃 + 烤漆/免漆木门 + 极窄铝镁合金卫生间门",
            "spec_size": "阳台封窗约 8-10㎡ + 室内门 3 樘",
            "budget_yuan": 9500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "阳台封窗确认立柱、转角、五金、发泡胶全包一口价；卫生间门选双层超白长虹玻璃（配油砂防透视）并装静音磁吸锁。",
            "reference_url": "",
        },
        {
            "name": "全屋开关插座面板、照明主灯射灯与简约双眼皮吊顶",
            "category": "hard_fit",
            "room": "whole",
            "priority": "standard",
            "brand_model": "公牛/施耐德无边框面板 + 高显指 Ra≥95 护眼吸顶灯 + 防眩射灯",
            "spec_size": "约 55-65 个点位 + 客餐厅边吊/窗帘盒",
            "budget_yuan": 3500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "客厅选 4000K 中性光、卧室选 3500K-4000K 暖中性光；不做满吊无主灯省 5000+ 且不压层高，只做极简窗帘盒与双眼皮边吊。",
            "reference_url": "",
        },
        {
            "name": "开荒保洁、建筑垃圾清运、成品保护与量房杂费",
            "category": "other",
            "room": "whole",
            "priority": "standard",
            "brand_model": "物业清运 + 深度开荒保洁 + 门窗地面保护膜",
            "spec_size": "75㎡ 全流程杂项包干",
            "budget_yuan": 1500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "开荒保洁在定制柜安装后、家具进场前做一次，注意提醒保洁勿用强酸清洗五金和柔光砖表面。",
            "reference_url": "",
        },
        {
            "name": "客餐厅家具（三人位沙发 + 实木/岩板餐桌椅 + 简约茶几）",
            "category": "furniture",
            "room": "living",
            "priority": "standard",
            "brand_model": "可拆洗耐磨布艺/猫抓布沙发（2.4-2.6m）+ 1.3-1.4m 原木餐桌配 4 椅",
            "spec_size": "沙发长 ≤2.6m；餐桌 1350×800mm",
            "budget_yuan": 6000.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "刚需客厅切忌买过宽大沙发压迫动线，留足 90cm 以上主通道；茶几选轻便小圆几或可移动边几，客厅更显大。",
            "reference_url": "",
        },
        {
            "name": "客厅 75 寸智能电视与全屋千兆 Mesh 路由器",
            "category": "appliance",
            "room": "living",
            "priority": "standard",
            "brand_model": "75 寸高刷新 Mini-LED/高色域电视 + Wi-Fi 6 千兆路由器套装",
            "spec_size": "视距 2.8-3.2m 适配 75 寸挂墙",
            "budget_yuan": 2400.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "电视墙提前预埋 50mm PVC 穿线管隐藏电源与 HDMI 线，挂架安装高度以坐姿视线平齐屏幕中下 1/3 为宜。",
            "reference_url": "",
        },
        {
            "name": "全屋遮光窗帘、轨道与基础软装收纳小件",
            "category": "soft_decor",
            "room": "whole",
            "priority": "standard",
            "brand_model": "85%-95% 物理遮光雪尼尔/棉麻窗帘 + 静音纳米轨道 + 客厅幻影纱",
            "spec_size": "客厅 1 窗 + 2 卧室窗（含高温定型）",
            "budget_yuan": 1600.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "网购寄样看色比实体店省一半；窗帘盒预留宽度单轨 ≥12cm、双轨 ≥20cm，离地 1.5-2cm 不拖灰。",
            "reference_url": "",
        },
        # --- 入住后补 / 品质升级 (optional) ---
        {
            "name": "解放双手三件套（嵌入式洗碗机 + 热泵烘干机 + 扫拖机器人）",
            "category": "appliance",
            "room": "kitchen",
            "priority": "optional",
            "brand_model": "13-15 套嵌入式洗碗机 + 10kg 热泵烘干机 + 自动上下水扫拖基站",
            "spec_size": "洗碗机 600×600×775mm；扫地机基站位 450×500mm",
            "budget_yuan": 9500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "即便暂缓购入，也务必在水电和橱柜阶段预留好 600mm 洗碗机位、阳台叠放插座以及扫地机自动上下水接口。",
            "reference_url": "",
        },
        {
            "name": "次卧/书房完善（升降书桌、人体工学椅与储物床/衣柜）",
            "category": "furniture",
            "room": "second_bed",
            "priority": "optional",
            "brand_model": "1.4m 电动升降桌 + 人体工学椅 + 1.5m 简约客床/折叠沙发床",
            "spec_size": "次卧约 9-10㎡ 书房兼客房布局",
            "budget_yuan": 5500.0,
            "actual_yuan": None,
            "status": "planning",
            "funding_source": "self",
            "buying_tips": "不急着做固定死榻榻米，留白配成品升降桌与可移动家具，未来按家庭阶段灵活切换书房、客房或儿童房。",
            "reference_url": "",
        },
    ]
    return [
        {
            "id": f"wish-{idx:02d}",
            "kind": "wishlist",
            "sort_order": idx,
            "payload": item,
        }
        for idx, item in enumerate(items, start=1)
    ]


def _default_stage_entries() -> list[dict[str, Any]]:
    stages: list[dict[str, Any]] = [
        {
            "stage_key": "handover_design",
            "title": "收房验房与量房规划",
            "est_days": 5,
            "summary": "完成毛坯房全面验房整改，敲定平面动线、收纳分区与核心家电清单，确定半包/清包合作方并签闭口合同。",
            "status": "pending",
            "checklist": [
                {"id": "st1-1", "text": "完成空鼓、渗漏、门窗、强弱电与上下水通水验房并留存问题单", "critical": True, "checked": False, "note": ""},
                {"id": "st1-2", "text": "精确量房并绘制平面布置图，确认门洞、梁柱与承重墙位置", "critical": True, "checked": False, "note": ""},
                {"id": "st1-3", "text": "锁定冰箱、洗衣机、洗碗机、燃气热水器型号及预留尺寸", "critical": True, "checked": False, "note": ""},
                {"id": "st1-4", "text": "对比 2-3 家施工报价单，签订闭口清单合同并完成物业装修报备", "critical": True, "checked": False, "note": ""},
            ],
        },
        {
            "stage_key": "demolition_window",
            "title": "拆改砌墙与封窗量尺",
            "est_days": 5,
            "summary": "完成非承重墙体拆改、新建隔墙与门洞修整，同步安排封窗复尺下单与入户成品保护。",
            "status": "pending",
            "checklist": [
                {"id": "st2-1", "text": "入户门、弱电箱、燃气表及地面做好成品保护膜包裹", "critical": False, "checked": False, "note": ""},
                {"id": "st2-2", "text": "新建墙体植筋挂铁丝网并砌防潮止水梁，顶部斜砌收口", "critical": True, "checked": False, "note": ""},
                {"id": "st2-3", "text": "预约封窗商家上门精测，确认型材壁厚、玻璃配置与安装费明细", "critical": True, "checked": False, "note": ""},
                {"id": "st2-4", "text": "建筑垃圾装袋清运至物业指定堆放点，核对水电交底现场放线", "critical": False, "checked": False, "note": ""},
            ],
        },
        {
            "stage_key": "plumbing_electric",
            "title": "水电改造与点位留底",
            "est_days": 10,
            "summary": "全屋隐蔽工程核心阶段：完成强弱电布线、给排水改造、打压测试与全屋管线照片/VR 留底。",
            "status": "pending",
            "checklist": [
                {"id": "st3-1", "text": "全屋开关底盒预留零火线，厨房/卫生间/空调/冰箱分设独立回路", "critical": True, "checked": False, "note": ""},
                {"id": "st3-2", "text": "强弱电交叉处包锡箔纸防干扰，客卧预埋超六类网线通回弱电箱", "critical": True, "checked": False, "note": ""},
                {"id": "st3-3", "text": "核对进场电线、PPR 水管防伪码，确认开槽不切断钢筋", "critical": True, "checked": False, "note": ""},
                {"id": "st3-4", "text": "水管打压 0.8MPa 保压 30 分钟掉压 ≤0.05MPa，记录验收照片", "critical": True, "checked": False, "note": ""},
                {"id": "st3-5", "text": "封槽前逐房间拍摄高清管线走位视频并标注离地尺寸存档", "critical": True, "checked": False, "note": ""},
            ],
        },
        {
            "stage_key": "waterproof_tiling",
            "title": "泥瓦防水与瓷砖铺贴",
            "est_days": 15,
            "summary": "完成厨卫阳台防水闭水试验、门槛石止水墩、全屋通铺瓷砖及窗台石安装。",
            "status": "pending",
            "checklist": [
                {"id": "st4-1", "text": "卫生间淋浴区防水刷至 1.8m 以上、门槛石下砌混凝土止水墩", "critical": True, "checked": False, "note": ""},
                {"id": "st4-2", "text": "闭水试验蓄水满 48 小时，前往楼下天花板查验无渗漏后签字", "critical": True, "checked": False, "note": ""},
                {"id": "st4-3", "text": "贴砖前更换厨房不锈钢止逆阀，包立管做好隔音棉包裹", "critical": True, "checked": False, "note": ""},
                {"id": "st4-4", "text": "审核全屋地砖通铺排砖图，全瓷墙砖按规范刷背胶配瓷砖胶薄贴", "critical": True, "checked": False, "note": ""},
                {"id": "st4-5", "text": "瓷砖铺贴后敲检空鼓率与卫生间排水坡度（不积水），清理缝隙准备美缝", "critical": False, "checked": False, "note": ""},
            ],
        },
        {
            "stage_key": "carpentry",
            "title": "木工吊顶与基层打底",
            "est_days": 7,
            "summary": "完成极简双眼皮边吊、窗帘盒、中央/风管机封口（如有）及门洞基层打底，同步做美缝与定制初尺。",
            "status": "pending",
            "checklist": [
                {"id": "st5-1", "text": "轻钢龙骨吊顶转角采用 L 型整板裁切，接缝留 V 型槽防开裂", "critical": True, "checked": False, "note": ""},
                {"id": "st5-2", "text": "核对窗帘盒净宽（双轨 ≥20cm）与电动窗帘电源点位", "critical": False, "checked": False, "note": ""},
                {"id": "st5-3", "text": "封窗与入户门槛收口完成后，安排全屋定制与木门精准复尺", "critical": True, "checked": False, "note": ""},
                {"id": "st5-4", "text": "瓷砖彻底干透后完成全屋美缝施工并检查阴阳角收边", "critical": False, "checked": False, "note": ""},
            ],
        },
        {
            "stage_key": "painting",
            "title": "油漆腻子与墙面乳胶漆",
            "est_days": 12,
            "summary": "完成墙面冲筋找平、挂网防裂、两遍腻子打磨及一底两面乳胶漆涂刷，确保柜体贴墙垂平不留大缝。",
            "status": "pending",
            "checklist": [
                {"id": "st6-1", "text": "衣柜、餐边柜、踢脚线贴墙区域做重点垂平找平（误差 ≤3mm）", "critical": True, "checked": False, "note": ""},
                {"id": "st6-2", "text": "开槽处与新旧墙接缝满挂耐碱网格布，门洞阴阳角加护角条", "critical": True, "checked": False, "note": ""},
                {"id": "st6-3", "text": "腻子完全干透后带手电筒侧照验收打磨平整度，再刷底漆面漆", "critical": True, "checked": False, "note": ""},
                {"id": "st6-4", "text": "保留少量同批次剩余面漆，待定制与家具进场后统一修补磕碰", "critical": False, "checked": False, "note": ""},
            ],
        },
        {
            "stage_key": "custom_install",
            "title": "主材安装与全屋定制",
            "est_days": 15,
            "summary": "按厨卫吊顶 → 橱柜 → 室内门 → 全屋定制 → 开关灯具 → 卫浴洁具顺序衔接进场安装。",
            "status": "pending",
            "checklist": [
                {"id": "st7-1", "text": "厨卫铝扣板吊顶、浴霸与烟机止逆管先装，再装橱柜与台面", "critical": True, "checked": False, "note": ""},
                {"id": "st7-2", "text": "全屋定制板材进场先核对品牌标、板厚与花色，再开箱组装", "critical": True, "checked": False, "note": ""},
                {"id": "st7-3", "text": "安装开关插座面板与灯具后逐一用相位仪通电测试零火地线", "critical": True, "checked": False, "note": ""},
                {"id": "st7-4", "text": "马桶、浴室柜、花洒与角阀安装后通水满测半小时无滴漏", "critical": True, "checked": False, "note": ""},
                {"id": "st7-5", "text": "全部收边玻璃胶选用防霉中性胶，检查所有柜门铰链阻尼与门缝均匀度", "critical": False, "checked": False, "note": ""},
            ],
        },
        {
            "stage_key": "furnishing_movein",
            "title": "家具家电进场与除醛入住",
            "est_days": 10,
            "summary": "完成全屋深度开荒保洁、大家电家具送装、墙面补漆以及持续通风除醛检测，安心入住。",
            "status": "pending",
            "checklist": [
                {"id": "st8-1", "text": "安排深度开荒保洁（重点清理窗轨、柜内木屑与地漏建筑残渣）", "critical": False, "checked": False, "note": ""},
                {"id": "st8-2", "text": "空调、冰箱、洗衣机、烟灶热水器与窗帘陆续送装并现场试机", "critical": True, "checked": False, "note": ""},
                {"id": "st8-3", "text": "床垫、沙发、餐桌等家具入场摆放，油漆工统一完成磕碰修补", "critical": False, "checked": False, "note": ""},
                {"id": "st8-4", "text": "全屋开窗通风配工业风扇加速换气，密闭 12 小时后做空气达标检测", "critical": True, "checked": False, "note": ""},
                {"id": "st8-5", "text": "整理水电留底图、保修卡与合同票据归档，结清最终验收尾款", "critical": False, "checked": False, "note": ""},
            ],
        },
    ]
    return [
        {
            "id": f"stage-{idx:02d}",
            "kind": "stage",
            "sort_order": idx,
            "payload": stage,
        }
        for idx, stage in enumerate(stages, start=1)
    ]


def _default_note_entries() -> list[dict[str, Any]]:
    notes: list[dict[str, Any]] = [
        {
            "note_kind": "dimension",
            "title": "常用大家电预留尺寸速查表",
            "tag": "家电预留",
            "spec_value": "冰箱 / 洗烘 / 洗碗机 / 热水器",
            "content": (
                "1. 零嵌十字门冰箱（450-500L）：预留宽 850-910mm × 深 620-650mm × 高 1920mm，底部散热左右各留 5-10mm。\n"
                "2. 洗烘套装（10kg 叠放）：预留宽 650mm × 深 650mm × 高 1780-1820mm，电源与冷水上水放侧柜避免顶出机身。\n"
                "3. 嵌入式洗碗机（13-15 套）：标准开孔宽 605mm × 深 600mm × 高 775-805mm，进排水与插座放相邻水槽柜内。\n"
                "4. 燃气热水器（16L）：预留宽 450mm × 高 650mm，冷热水口间距约 120-150mm，烟管出墙孔径 70-80mm。"
            ),
            "link_url": "",
        },
        {
            "note_kind": "dimension",
            "title": "全屋人体工学与开关插座高度参考",
            "tag": "人体工学",
            "spec_value": "台面 / 开关 / 床与过道",
            "content": (
                "1. 厨房台面高度 = 常用做饭人身高 / 2 + 5cm（常规 82-86cm）；吊柜底部离台面 65-70cm 不碰头。\n"
                "2. 常规开关离地 125-130cm；普通墙面插座离地 30-35cm；床头双控开关+五孔插座离床垫顶面高 15-20cm（约离地 65-70cm）。\n"
                "3. 卧室床尾/床侧过道 ≥60cm（带平开衣柜门 ≥80cm）；餐厅桌边到墙/餐边柜留 ≥80cm 拉椅通道；客厅主通道 ≥90cm。"
            ),
            "link_url": "",
        },
        {
            "note_kind": "style",
            "title": "现代原木简约配色与材质搭配原则",
            "tag": "配色落地",
            "spec_value": "70% 浅暖白 + 20% 原木 + 10% 深灰/绿植",
            "content": (
                "1. 遵循 7:2:1 配色法则：70% 墙顶地保持统一低饱和浅暖色（大白/菱花白墙面 + 浅暖灰柔光砖），20% 柜门与室内门选统一原木或奶白色，10% 用窗帘、挂画、抱枕和绿植点缀。\n"
                "2. 全屋灯光色温统一：客餐厅与厨卫选 4000K 中性光、卧室选 3500K-4000K，显色指数 Ra≥95，拒绝高饱和彩光灯带。\n"
                "3. 踢脚线尽量同色系极简款（4-6cm 实木或铝合金），减少视觉割裂感，小户型更显通透。"
            ),
            "link_url": "",
        },
        {
            "note_kind": "vendor",
            "title": "半包 vs 独立清包 vs 全包模式对比",
            "tag": "施工模式",
            "spec_value": "75㎡ 刚需首选半包",
            "content": (
                "1. 半包（推荐）：工长/施工队包人工+水电防水腻子辅材，业主自购瓷砖、定制、门窗、洁具与家电；兼顾预算可控、主材透明与精力平衡。\n"
                "2. 独立清包：人工和辅材全部分开找，能省 10%-15%，但工序衔接、补料跑腿与责任划分极耗时间，适合时间充裕的业主。\n"
                "3. 整装全包：最省心但溢价高且隐蔽主材常限指定二三线型号，若选择务必逐项核对品牌型号并写入闭口增项上限。"
            ),
            "link_url": "",
        },
        {
            "note_kind": "vendor",
            "title": "施工付款比例与关键节点验收底线",
            "tag": "合同付款",
            "spec_value": "3 : 3 : 3 : 1 节点付款",
            "content": (
                "1. 建议按「开工进场 25%-30% → 水电验收合格 30% → 泥木油漆完工验收 30% → 竣工验收结算 10%」分批支付，严禁开工一次性预付过半。\n"
                "2. 定制柜与门窗：复尺下单付定金 50%-60%，货到核验无损付 30%，全部安装调试完结无质量问题付清 10%-20% 尾款。\n"
                "3. 任何口头承诺（品牌升级、免费项目、工期违约金）全部补录微信确认或手写附件签字。"
            ),
            "link_url": "",
        },
        {
            "note_kind": "reference",
            "title": "毛坯房主材采买顺序与提前备货周期",
            "tag": "排期备货",
            "spec_value": "避免等货停工",
            "content": (
                "1. 开工前 1-2 周定：封窗（生产 20-30 天）、防盗门/入户门、核心嵌入式家电型号。\n"
                "2. 水电阶段定：全屋瓷砖与美缝色号、地漏、止逆阀、橱柜初尺。\n"
                "3. 泥瓦完工贴砖后立刻约：全屋定制与室内木门精准复尺（生产周期 25-40 天）、浴室柜与洁具下单。\n"
                "4. 油漆阶段下单：开关面板、全屋灯具、窗帘寄样选色、大件家具排产发货。"
            ),
            "link_url": "",
        },
    ]
    return [
        {
            "id": f"note-{idx:02d}",
            "kind": "note",
            "sort_order": idx,
            "payload": note,
        }
        for idx, note in enumerate(notes, start=1)
    ]


def default_renovation_entries() -> list[dict[str, Any]]:
    """返回约 75㎡ 毛坯刚需新房的默认全案条目（16 避坑 + 16 清单 + 8 流程 + 6 笔记）。"""
    return [
        *_default_pitfall_entries(),
        *_default_wishlist_entries(),
        *_default_stage_entries(),
        *_default_note_entries(),
    ]



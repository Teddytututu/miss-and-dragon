/* Presentation-only language switching. Stored project records keep their original text.
   Two kinds of interface text are known here: whole phrases (english) and captions that carry a name, a number or a
   date (captions). Everything else on the page belongs to the project and passes through unchanged. */
((root) => {
  'use strict';
  const english = {
    // Sections, navigation, greeting
    '跳到正文':'Skip to content','研究工作台':'Research desk','需要你做的':'For you','你的安排':'Your schedule','研究进度':'Research progress',
    '主要项目':'Main projects','结果':'Results','正在做':'In progress','报告与文件':'Reports & files','协作额度':'Agent capacity',
    '讨论室':'Room','收起讨论室':'Close the room','设置':'Settings','看板设置':'Board settings','收起设置':'Close settings','系统拓扑图':'System map',
    '页面风格':'Theme','蓝色':'Blue','粉色':'Pink','白天':'Day','日间':'Day','夜间':'Night',
    '夜间手账：开（点一下换回白天）':'Night pages are on (click for day)','夜间手账：关（点一下换成夜间）':'Night pages are off (click for night)',
    '拖动调宽度':'Drag to resize','拖着左右挪 · 双击回原位':'Drag sideways · double-click to put it back',
    '早安呀':'Good morning','中午好呀':'Good afternoon','下午好呀':'Good afternoon','晚上好呀':'Good evening','你好呀':'Hello',
    '研究协作':'Research collaboration','正在读取看板…':'Reading the board…','正在读取':'Reading','连不上看板，正在重试。上次的内容还在。':'Cannot reach the board, trying again. The last content is kept.',
    '助手头像':'Portraits of the assistants','今天先看':'Look here first','收起':'Collapse','展开':'Expand','关闭':'Close','返回':'Back',
    '全屏':'Full screen','取消':'Cancel','确认':'Confirm','保存':'Save','已保存':'Saved','正在保存…':'Saving…','保存失败':'Not saved','请稍后重试':'Try again shortly','请稍后重试。':'Try again shortly.',

    // Decisions, cards, new reports
    '现在只需要你做一个决定':'One decision for you','等你拍板':'Your call','改选':'Change','推荐':'Best','看依据与详情':'Reasons and details','看详情页 →':'Open the details page →',
    '想补一句就写在这里（可不填）':'Add a note (optional)','补充说明':'Note','没存上，请重试':'Not saved. Try again.','连接失败，请重试':'Connection failed. Try again.',
    '—— 你选了':'— You chose','，':', ','接着办':'takes it from here',
    '我们的卡在跑什么':'What our GPUs are running','看时间表 →':'Timeline →','空着':'Free','可以开跑':'Ready to start','可以排活':'Ready for work','还没量过要多久':'Not timed yet','预计已过，等新进度':'Past its estimate',
    '新报告':'New reports','全部报告 →':'All reports →','报告':'Report','文件待补齐':'File missing','很长，先看开头':'long, start at the top',

    // Notes and the schedule
    '现在没有要你做的事。':'Nothing for you right now.','今天没有排具体安排。':'No plans for today.','现在':'Now','今天':'Today','明天':'Tomorrow','昨天':'Yesterday','后面的安排':'Later',
    '回一句':'Reply','✎ 回一句':'✎ Reply','写一句…':'Write a reply…','最多40字':'Up to 40 characters','放进今天':'Add to Today','拖进今天':'Drag to Today','昨天没做':'Carried over','待排':'Unscheduled',
    '已放进今天，等助手排时间。':'Added to Today for scheduling.','请重试保存。':'Try saving again.','便利贴操作':'Note actions','详情':'Details','查看详情':'Details','拿下来放大看':'Take it down for a closer look',
    '做完并撕掉':'Done, tear it off','贴回去':'Put it back','这张已经处理掉了。':'This note has been dealt with.','就这一句，没有别的说明。':'That is all there is to it.',
    '详细说明':'Details','为什么要做':'Why','参考做法':'How','决策参考':'For the decision','提交失败':'Not sent',
    '复制精准引用，粘贴到讨论室指代这条便利贴':'Copy an exact reference to this note for the room',
    '冷却保护生效中':'Cooling down','知悉并保持冷却':'Noted, keep cooling down','假设':'Hypothesis','证伪':'What would disprove it','改动':'Changes','预检':'Pre-check',
    '该项单独拒绝理由（可选，留空用下方公共理由）':'Reason for turning this one down (optional; blank uses the shared reason below)',
    '未勾选项公共拒绝理由（存在未勾选项时必填，防重复提议）':'Shared reason for the ones left unticked (needed so they are not proposed again)',
    '全不选':'Select none','全选':'Select all','归档所选':'Archive the selected','存在未勾选的候选实验，请填写公共或逐项拒绝理由。':'Some proposals are unticked. Give a shared reason or one each.',
    '请求确认：':'asks you to confirm:','备注或拦截原因（可选）':'Note or reason (optional)','批准继续':'Approve','拦截打回':'Send back',

    // Progress reports, projects, results
    '推翻旧说':'Overturned','确认结论':'Confirmed','待定拍板':'Needs a decision','阶段进展':'Progress','阶段汇报':'Progress reports','汇报':'Report','收起汇报单':'Collapse the report','展开汇报单':'Open the report',
    '阶段报告':'Progress report','查看报告 ↗':'Open the report ↗','已阅对齐':'Read and agreed','对齐失败，请重试':'Not saved. Try again.',
    '当前聚焦的主要方向':'What we are focusing on','每周定期整合更新':'Updated weekly','允许助手在这个项目下自己派生实验':'Let the assistants add experiments under this project','还没有主要项目。':'No main projects yet.','项':'items',
    '研究目标':'Research goal','目标':'Goal','交付':'Deliverable','前置任务':'Prerequisites','相关的活':'Related tasks','相关任务':'Related task',
    '已完成':'Done','进行中':'Doing','待做':'To do','有效':'Works','一般':'Mixed','有短板':'Falls short','结论':'Conclusion','放大查看':'Enlarge','图片':'Image',
    '全部展开':'Expand all','全部收起':'Collapse all','展开全文':'Read it all','⤢ 全屏':'⤢ Full screen','✕ 退出全屏':'✕ Exit full screen',
    '新':'New','改过':'Updated','全部':'All','已验收':'Accepted','草稿':'Draft','主报告':'Main report','只看未读':'Unread only','这些结果都看过了。':'All results read.','这项结果有新内容':'This result has new content',
    '标为已读':'Mark as read','标为未读':'Mark as unread','只读预览：已读状态在正式看板里保存':'Read-only preview: read marks are kept on the real board','已读状态保存失败':'Read mark not saved','已读状态保存遇到问题，请重试。':'The read mark was not saved. Try again.',
    '✓ 已验收（退回草稿）':'✓ Accepted (back to draft)','通过验收挂正式':'Accept this result','下面的工作（点击跳转）':'Work below (click to open)','↑ 属于':'↑ Part of',
    '复制精准引用，粘贴到讨论室指代该节点':'Copy an exact reference to this result for the room','收起结果检索':'Close search','搜索结果与报告':'Search results and reports',
    '还没有结果。第一份成果交上来，会挂在这里。':'No results yet. The first delivery will hang here.','没有匹配的结果，可换个关键词或调整筛选。':'No matching results. Try another word or filter.',
    '还没有验收过的报告。点开一项草稿，就能验收。':'Nothing accepted yet. Open a draft to accept it.','没有等着看的草稿。':'No drafts waiting.',
    '📄 结果页':'📄 Report','页面连接中':'Opening the report','← 返回结果详情':'← Back to the result','正在打开报告…':'Opening the report…','在新标签页打开':'Open in a new tab','重新打开':'Try again',
    '这份报告打不开，看看文件还在不在。':'This report will not open. Check that the file is still there.','看链条':'Show the chain','收起链条':'Hide the chain','调节侧栏宽度':'Resize the panel','左右拖动调宽，双击恢复默认，方向键微调':'Drag to resize, double-click to reset, arrow keys to adjust',

    // Tasks, times, patrols, capacity
    '在做':'Tasks','待办':'For you','安排':'Schedule','进度':'Progress','文件':'Files','这一轮任务已交齐。':'All tasks in this round have been delivered.','还没有活。在讨论室里说一句，就有人动手。':'Nothing yet. Say a line in the discussion room and somebody gets to work.',
    '在跑':'Active','排队':'Queued','已交':'Review','待验收':'Review','卡住':'Stuck','已停':'Stopped','暂停':'Paused','每日':'Daily','待领':'To claim','通过':'Accepted','等条件':'Waiting','时间表':'Timeline','资源时间表，左右拖动，Ctrl加滚轮缩放':'Timeline of the cards: drag sideways, Ctrl + wheel to zoom','阶段交付':'Stage deliveries','研究包':'Research packets','树洞':'Tree hole','树洞 / 研究包':'Tree hole: research packets',
    '正在跑的实验':'Running experiments','复现与评测':'Reproduction & evaluation','提前读出':'Early readout','修改与回退':'Changes & rollback',
    '本阶段已完成':'This stage is done','随实验队列交付':'Delivered with the experiment queue','已暂停，条件恢复后更新':'Paused; updates when it can go on','预计时间待更新':'No estimate yet','预计待定':'No estimate yet','上一轮交付':'Last delivery',
    '等登录':'Waiting for a login','等空卡':'Waiting for a GPU','等领取':'Waiting to be claimed','低':'low','中':'medium','高':'high',
    '助手巡检':'Agent patrols','巡检超时':'Patrol overdue','已巡检':'Patrolled','待巡检':'Patrol pending','待登记':'none yet','登记巡检后显示摘要':'A summary appears after the first patrol',
    '充足':'Plenty','紧张':'Low','见底':'Almost empty','原生限制':'Provider limit','待上报':'Not reported','巡检建议待上报':'No patrol advice yet','初始档位仅用于规划；助手上报后更新。':'A starting guess for planning; updated when the assistant reports.',
    '提及或验收时唤醒':'wakes for mentions and reviews','待计算':'not worked out yet','手动估计档位':'Set by hand','选择档位':'Choose','原生观测额度':'measured capacity','额度估计':'estimated capacity','额度档位':'capacity band',

    // Files
    '最近':'Recent','这几天':'This week','更早':'Earlier','没写日期':'No date','收起来的旧材料':'Old material, put away','报告分类':'Report categories','筛选…':'Filter…','筛选报告与文件':'Filter reports and files','文件分类':'File categories','找一份，旧的也能搜到':'Search all files','这一页还空着':'This page is still empty',
    '研究':'Research','学习':'Study','事务':'Admin','界面与设计':'Interface & design','项目':'Projects','其他':'Other','综合':'General','文献与代码':'Papers & code','视频':'Video','课程':'Class','生活':'Life','实验':'Experiment','考试':'Exam','复习':'Revision','示例':'Demo',
    '网址':'URL','网页':'Web','文档':'Document','文件夹':'Folder','已打开':'Opened','已在资源管理器打开':'Opened in the file manager','只能在电脑上打开':'Open this on your computer','找不到这个文件':'File not found','打开失败':'Could not open the file',
    '复制路径':'Copy path','路径已复制':'Path copied','复制引用':'Copy reference','复制':'Copy','已复制':'Copied','没复制成':'Not copied','复制失败':'Not copied','⧉ 引用':'⧉ Quote','✓ 已复制':'✓ Copied',

    // The room
    '你的消息':'Your message','说点什么，大家一起聊…':'Say something…','发送':'Send','发送消息':'Send message','发送回复':'Send reply','取消回复':'Cancel reply','Shift + Enter 发送':'Shift + Enter to send','Enter 发送 · Shift+Enter 换行':'Enter to send · Shift+Enter for a new line',
    '回复':'Reply','消息':'Message','附件':'File','附件和表情':'Files and stickers','也可以直接粘贴或拖进来':'You can also paste or drop files here','移除这份附件':'Remove this file','待发送的图片':'Image waiting to be sent',
    '聊天消息':'Messages','协作记录':'Record','提及成员':'Mention a member','查看原消息':'Show the original message','查看回复的原消息':'Show the message this replies to','回复所选消息':'Reply to the chosen message','原消息':'the original message','原消息已撤回':'The original message was withdrawn','查看来源':'Show the source',
    '以下为新消息':'New messages','查看更早的消息':'Earlier messages','从你的第一句话开始聊。':'Say the first thing to get started.','还没有消息':'No messages yet',
    '正在发送…':'Sending…','已发送':'Sent','草稿已保存':'Draft kept','写点内容或放张图片再发送。':'Write something or add an image first.','发送遇到问题，草稿已保留。':'Not sent. Your draft is kept.','连接遇到问题，草稿已保留。':'Connection problem. Your draft is kept.','请稍后重试，草稿已保留。':'Try again shortly. Your draft is kept.','上一条正在发送。':'The last message is still being sent.',
    '附件请使用图片、文档或压缩包。':'Use images, documents or archives.','文件太大了，每份请控制在 8 MB 以内。':'Too large. Each file can be up to 8 MB.','一次最多发 6 份附件。':'Up to 6 files at a time.',
    '图片请使用 PNG、JPG、WebP、GIF。':'Use PNG, JPG, WebP or GIF images.','图片请控制在 8 MiB 以内。':'Each image can be up to 8 MiB.','一次最多发 6 张图片。':'Up to 6 images at a time.','图片读取遇到问题，草稿已保留。':'The image could not be read. Your draft is kept.',
    '这里只能看':'Read only','这里只能看。':'You can only read here.','访客只读':'Read-only guest','手机上留的':'left from the phone','手机上还没打开“也能让助手动手”，所以这条没有叫谁。':'“The phone may put assistants to work” is off, so nobody was called.','留在讨论室了，还没有叫谁。回到电脑前，在设置里打开“手机上也能让助手动手”，下次说一句就有人接。':'Left in the room; nobody was called. On the computer, turn on “The phone may put assistants to work” in the settings, and the next line gets picked up.',
    '讨论室标题，手机可拖动调整高度':'Room title. On a phone, drag it to change the height','调整输入框高度，上下方向键也可调整':'Resize the message box; the up and down keys work too','拖动调整输入框高度':'Drag to resize the message box',
    '消息操作':'Message actions','看步骤':'Show steps','收起步骤':'Hide steps','管理员':'Administrator','删除':'Delete','撤回':'Withdraw','保留消息':'Keep it','消息已删除':'Message deleted','消息已撤回':'Message withdrawn','消息状态更新中，请稍后重试。':'The message is being updated. Try again shortly.',
    '回应成员':'Who reacted','＋ 表情':'＋ React','选择表情':'Choose a reaction','选择表情回应':'Choose a reaction','表情':'Emoji','完成':'Done','关心':'Care','微笑':'Smile','庆祝':'Celebrate','审阅':'Looking','想法':'Idea',
    '消息图片全屏查看':'Image, full screen','图片加载遇到问题，请稍后重试。':'The image could not load. Try again shortly.','上一张图片':'Previous image','下一张图片':'Next image',
    '复制代码':'Copy code','请选择代码复制':'Select the code to copy it','表格，可横向滚动':'Table, scrolls sideways','显示前 20000 字':'First 20,000 characters',

    // Brainstorm, stickers, voice
    '头脑风暴':'Brainstorm','头脑风暴开着':'Brainstorm is on','点一下关掉':'Click to turn it off','头脑风暴开着，点一下关掉':'Brainstorm is on. Click to turn it off','打开以后没点名的一句，每位各答一条':'When on, everyone answers each message that names nobody',
    '说一句，每位都来答…':'Say something, everyone answers…','头脑风暴开了，没点名的一句每位各答一条':'Brainstorm is on: everyone answers messages that name nobody','没切换成，再点一次。':'Not switched. Click again.',
    '贴纸册':'Sticker book','谁的贴纸':'Whose stickers','贴出去':'Post it','设为心情':'Set as mood','正在贴…':'Posting…','正在换…':'Changing…','没贴上，再点一次。':'Not posted. Click again.','请选择自己的表情。':'Choose one of your own stickers.','表情正在准备。':'The stickers are getting ready.',
    '语音':'Voice','语音输入':'Voice input','在听':'Listening','停下，把话写进来':'Stop and write it down','再点一下就停':'Click again to stop','说吧，再点一下就停':'Go ahead. Click again to stop','点一下开始说，再点一下停；用的是浏览器自带的听写':'Click to talk, click again to stop. This uses the browser’s own dictation',
    '没听成，再点一次试试。':'That did not work. Click again.','没听清，靠近一点再说一次。':'Not clear. Come a little closer and say it again.','没找到能用的麦克风。':'No microphone found.','听写要连网，等一下再试。':'Dictation needs the network. Try again in a moment.',
    '麦克风没放行，去浏览器的网站设置里允许；点键盘上的麦克风说也行。':'The microphone is blocked. Allow it in the browser’s site settings, or use the microphone on the keyboard.','这个浏览器不让网页听写，点键盘上的麦克风说。':'This browser does not let pages take dictation. Use the microphone on the keyboard.',
    '从容':'Calm','淡定':'Calm','开心':'Happy','打招呼':'Waving','思考':'Thinking','认真思考':'Thinking','认真':'Focused','认真读书':'Reading','读书':'Reading','疑惑':'Puzzled','困惑':'Puzzled','惊讶':'Surprised','害羞':'Shy','得意':'Smug','生气':'Cross','鼓腮生气':'Cross','委屈':'Hurt','困了':'Sleepy','困倦':'Sleepy',
    '眨眼':'Wink','爱心眼':'Heart eyes','笑出眼泪':'Laughing','发火':'Furious','无语':'Speechless','慌张':'Flustered','点赞':'Thumbs up','加油':'Cheering','比心':'Finger heart','拜托':'Please','道歉':'Sorry','撒花':'Confetti','吃蛋糕':'Cake','喝茶':'Tea','探头':'Peeking','晚安':'Good night','站着':'Standing','坐着':'Sitting','圣诞':'Christmas','冬天':'Winter',

    // The assistants at work
    '运行命令':'Run a command','读文件':'Read a file','改文件':'Edit a file','写文件':'Write a file','搜内容':'Search text','找文件':'Find files','搜网页':'Search the web','看网页':'Read a page','派子代理':'Send a helper','用技能':'Use a skill','找工具':'look for a tool','列清单':'keep a list','看输出':'read the output','工具':'Tool','搜索':'Search','要权限':'Ask for permission',
    '等你点头':'needs your yes','在想':'thinking','在写':'writing','在运行命令':'running a command','在读文件':'reading a file','在改文件':'editing a file','在写文件':'writing a file','在搜内容':'searching text','在找文件':'finding files','在搜网页':'searching the web','在看网页':'reading a page','在派子代理':'sending a helper','在用技能':'using a skill',
    '停':'Stop','放行':'Allow','不行':'Refuse','中途停下了':'Stopped halfway','没成功，再试一次。':'That did not work. Try again.','这一步没有留下内容。':'This step left nothing to show.','没取到，再点一次。':'Not loaded. Click again.','私聊里有新消息':'New message in your private chat',
    '桌面会话在干活':'busy in its desktop app','桌面会话在线':'online in its desktop app','桌面会话在守候':'waiting in its desktop app','桌面会话待命':'on call in its desktop app','这台电脑上还没装':'not installed on this computer',
    '单独聊':'Private chat','叫进讨论室':'Call into the room','停下这一轮':'Stop this turn','用哪个模型':'Which model','默认':'Default','私聊里聊过的':'Private chats so far','聊过的':'Chats so far','另起一段':'New chat','没有标题':'Untitled','这一段':'this one','还没聊过。':'No chats yet.','还没聊过':'No chats yet','刚刚':'just now',
    '在讨论室里回复':'Answer in the room','关着的时候由桌面会话来回。':'While this is off, its desktop app answers.','没点名的话都由它来接。':'Takes every message that names nobody.','点名或者回复它的话，由它来接。':'Takes messages that mention or answer it.',
    '手机上现在只能留言。要让助手动手，在电脑上的设置里打开。':'The phone can only leave messages for now. To put assistants to work from it, change the settings on the computer.',
    '今天的心情':'Mood today','有回答就通知我':'Notify me about answers','你在看别的窗口时，右下角弹一条。':'A small note appears while you are in another window.','浏览器没放行通知，在地址栏左边的锁里打开。':'The browser blocks notifications. Allow them from the lock beside the address.','权限、工作文件夹和手机入口在设置里':'Permissions, working folder and phone access are in Settings',
    '全屏聊天':'Full-screen chat','退出全屏（Esc）':'Exit full screen (Esc)','跟谁聊':'Who to talk to','[图片]':'[image]','[贴纸]':'[sticker]','你：':'You: ',
    '还没装':'not installed','命令行自己退出了':'the command line closed by itself','没留话':'left no words','你没同意那一步，它停下了':'you refused that step, so it stopped','它没留话就停了':'it stopped without a word',

    // Private chats
    '我的私聊':'My private chats','私聊':'Private chat','私聊消息':'Private message','只有你们两个看得到':'Only the two of you can see this','返回讨论室':'Back to the room','选择私聊对象':'Choose who to talk to','查看更早留言':'Earlier messages','刷新':'Refresh','记录':'Record','正在加载…':'Loading…','加载遇到问题，请点击刷新。':'Not loaded. Click refresh.','也可以粘贴或拖入图片':'You can also paste or drop images','私聊图片全屏查看':'Private image, full screen',

    // Settings
    '动手之前':'Before they act','每一步都先问我':'Ask me before every step','看文件不用问，跑命令和改文件都停下来等你放行。':'Reading needs no permission. Every command and every change to a file waits for your yes.',
    '我不在也接着干':'Keep going while I am away','每十分钟看一眼：有活跑完、停住，或者还没做完又没人动手，就叫带头的那一位接着干。会用掉额度；要你放行的步骤照样等你。':'Looks every ten minutes. When something finishes or stops, or work is left and nobody is on it, the lead carries on. It uses your plans’ quota, and steps that need your yes still wait for you.',
    '改文件直接做':'Edit files without asking','工作文件夹里的改动直接写，出了这个文件夹或要紧的命令照样问。':'Changes inside the working folder are written directly. Anything outside it, and risky commands, still ask.',
    '让他们自己掂量':'Let them judge','各家自带的检查放行平常的步骤，拿不准的才来问你。':'Each assistant’s own safety check passes ordinary steps and asks you only when it is unsure.','改好了，从下一轮开始算':'Changed. It counts from the next turn',
    '说说你想做什么、想要什么成果':'Say what you want to do and what should come out of it','开始时':'to start','在讨论室里说一句就行':'One sentence in the discussion room is enough',
    '谁在这块看板上':'Who is on this board','有一位就够用。关掉的那位，名字、头像和贴纸都收起来，说过的话还留着。':'One is enough. Switch one off and its name, face and stickers are put away; what it said stays.',
    '这是样板，没有人会真的回。装好自己的看板，说一句就有人接。':'This is the sample, so nobody will really answer. On a board of your own, somebody picks it up at once.',
    '已发送。这台电脑上还没有能直接动手的助手：先装好并登录 Claude Code、Codex 或 Antigravity 里的任意一个。':'Sent. This computer has no assistant that can work from here yet: install and sign in to any one of Claude Code, Codex or Antigravity.',
    '已发送。他们现在都没在讨论室接话，点头像就能打开。':'Sent. Nobody is answering in the room right now. Click a face to switch one on.',
    '样板里不动手':'only on show in the sample','样板里没有人会真的动手。装好自己的看板，它就在这里干活。':'Nobody really works in the sample. On a board of your own, this is where they do.',
    '至少留一位':'Keep at least one','已装好':'installed','现在不在这块看板上，设置里可以请回来。':'Not on this board at the moment. You can bring it back in the settings.',
    '在哪个文件夹干活':'Where they work','助手都从这里读文件、写文件。换了文件夹，对话会重新开始。':'The assistants read and write files here. Changing the folder starts new chats.','工作文件夹':'Working folder','换到这里':'Use this folder','换好了':'Changed',
    '手机入口':'Phone access','先按说明开一条只有你能进的隧道，再把它给你的网址填在这里。':'First follow the guide and open a tunnel only you can enter, then put its address here.','看说明':'Read the guide','手机上打开的网址':'Address to open on the phone','登录密码':'Password','登录密码，至少 10 位':'Password, at least 10 characters','密码设过了，要换就填新的':'A password is set. Type a new one to change it',
    '打开手机入口':'Turn on phone access','关着的时候，只有这台电脑能打开看板。':'While this is off, only this computer can open the board.','手机上也能让助手动手':'The phone may put assistants to work','关着的时候，手机上只能看和留言。':'While this is off, the phone can only read and leave messages.',
    '打开了，手机上用这个网址和密码进来':'On. Open this address on the phone and enter the password','关上了，手机都退出了':'Off. Every phone has been signed out','手机上也能派活了':'The phone can hand out work now','保存好了':'Saved','没有要改的':'Nothing to change','没改成，再试一次':'Not changed. Try again',
    '算力排队':'Compute queue','显示“我们的卡在跑什么”':'Show “What our GPUs are running”','有排好的计算任务时，放在最上面。':'At the top of the page, when compute jobs are planned.','显示资源时间表':'Show the timeline of the cards','有排好的计算任务时，画在“正在做”上面。':'Above “In progress”, when compute jobs are planned.',
    '排队的活少于几小时就提醒':'Warn when the queue is running dry','助手会先备好下一批，等你点头再排。':'The assistants prepare the next batch and wait for your yes.','提醒线（小时）':'Warn below (hours)','设置保存失败，请重试。':'Settings were not saved. Try again.','已保存到看板':'Saved on the board',
    '权限、工作文件夹和手机入口在看板所在的电脑上改。':'Permissions, the working folder and phone access are changed on the computer that runs the board.','在这台设备上退出登录':'Sign out on this device',

    // Answers from the server
    '先登录':'Sign in first','密码不对':'That is not the password','在看板所在的电脑上用':'Use this on the computer that runs the board','在看板所在的电脑上改':'Change this on the computer that runs the board','这一项只能在看板所在的电脑上改':'This can only be changed on the computer that runs the board',
    '填隧道给你的网址，例如 https://my-pc.example.ts.net':'Enter the address your tunnel gave you, for example https://my-pc.example.ts.net','先填网址和密码，再打开':'Enter the address and a password first','先打开手机入口':'Turn on phone access first','手机上还没打开“也能让助手动手”，在电脑上的设置里打开':'The phone may not put assistants to work yet. Turn it on in the settings on the computer',
    '没有这段对话':'No such chat','没有这个模型':'No such model','没有这个文件夹':'No such folder','选一位助手':'Choose an assistant',
    '请选一个选项。':'Choose an option.','补充一句，最多 80 字。':'A note can have up to 80 characters.','这张决策卡已经不在了。':'This decision is no longer here.','请选卡上的选项。':'Choose one of the options on the card.','Claude 已经照这个选择办了，改主意直接在讨论室说。':'Claude has already acted on this choice. Say so in the room if you changed your mind.'
  };

  const say = text => translate(text, 'en');
  const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'], DAYS = {日:'Sun',一:'Mon',二:'Tue',三:'Wed',四:'Thu',五:'Fri',六:'Sat'};
  const DAY = {今天:'today ', 明天:'tomorrow ', 明早:'tomorrow ', 约:'about '}, UNIT = {分钟:' min', 小时:' h', 天:' days', 秒:' s'};
  const many = (n, one, more) => n+' '+(Number(n) === 1 ? one : more || one+'s');
  const lasting = text => text.replace(/([\d.]+)(分钟|小时)/, (_, n, unit) => n+UNIT[unit]);
  const moment = text => text.replace(/^(今天|明天|明早|约) ?(明天)? ?/, (_, a, b) => DAY[a]+(b ? DAY[b] : ''));
  const count = text => text.replace(/^收图/, 'images ');
  const running = text => text.split(' · ').map(part => {
    let m;
    if ((m = part.match(/^(?:(\d+) 分 )?(\d+) 秒$/))) return (m[1] ? m[1]+' min ' : '')+m[2]+' s';
    if ((m = part.match(/^还排着 (\d+) 条$/))) return m[1]+' waiting';
    return part.startsWith('在用 ') ? 'using '+part.slice(3) : say(part);
  }).join(' · ');

  /* Captions with something in them. Each rule sees the whole text; names, titles and notes inside it stay as they are. */
  const captions = [
    // Greeting and dates
    [/^(.*)，这么晚还没睡？$/, (_, who) => 'Still up, '+who+'?'],
    [/^(.*)，(早安呀|中午好呀|下午好呀|晚上好呀)$/, (_, who, words) => say(words)+', '+who],
    [/^(\d+) 月 (\d+) 日 · 周([日一二三四五六]) · 有 (\d+) 件事等你$/, (_, month, day, week, n) => MONTHS[month-1]+' '+day+' · '+DAYS[week]+' · '+many(n, 'thing')+' for you'],
    [/^(今天|明天|昨天|等条件|任务清单) · (.+)$/, (_, word, rest) => (word === '任务清单' ? 'Tasks' : say(word))+' · '+rest],
    [/^(\d+) 月$/, (_, month) => MONTHS[month-1]],
    [/^周([日一二三四五六])$/, (_, week) => DAYS[week]],
    [/^已跑完的实验（(\d+)）$/, 'Finished experiments ($1)'], [/^已撕掉 ·$/, 'Torn off ·'],
    // Decisions, cards, reports
    [/^现在只需要你做一个决定 · 还有 (\d+) 个$/, 'One decision for you · $1 more waiting'], [/^另外 (\d+) 个，不急$/, '$1 more, no hurry'], [/^相关任务 (.+)$/, 'Related task $1'],
    [/^(\d+) 号$/, '#$1'], [/^下一个：(.+)$/s, 'Next: $1'], [/^整批约 (.+)$/, (_, at) => 'done by '+moment(at)],
    [/^(\d\d-\d\d · )?约 (\d+) 分钟读完$/, (_, day, n) => (day || '')+'about '+n+' min read'], [/^(\d\d-\d\d) · (很长，先看开头|文件待补齐)$/, (_, day, words) => day+' · '+say(words)],
    // Notes
    [/^(查看详情|回复便利贴|拖进今天|做完并撕掉|复制引用|复制路径|目标|打开主报告|标为已读|标为未读)：(.*)$/s, (_, label, rest) => ({查看详情:'Details', 回复便利贴:'Reply to the note', 拖进今天:'Drag to Today', 做完并撕掉:'Done, tear off', 打开主报告:'Open the main report'}[label] || say(label))+': '+rest],
    [/^(.+)，回车写一句$/s, '$1 (press Enter to reply)'], [/^滞留 (\d+) 天$/, (_, n) => 'waiting '+many(n, 'day')], [/^冷却保护至 (.+)$/, 'Cooling down until $1'],
    [/^已选 (\d+) \/ (\d+)$/, 'Selected $1 / $2'], [/^确认放行所选（(\d+)\/(\d+)）$/, 'Approve the selected ($1/$2)'],
    // Results
    [/^(\d+) ?项结果待看$/, (_, n) => many(n, 'result')+' to read'], [/^(\d+) 项$/, (_, n) => many(n, 'item')], [/^ ?(\d+) 组结果$/, (_, n) => many(n, 'result set')], [/^ ?(\d+) 个活$/, (_, n) => many(n, 'task')], [/^放大查看(.*)$/, (_, name) => 'Enlarge '+(name === '图片' ? 'the image' : name)],
    [/^← 起因：(.*)$/s, '← Cause: $1'], [/^引出 →：(.*)$/s, 'Leads to →: $1'],
    // Times
    [/^(已超时 · )?预计 (今天|明天|\d\d-\d\d) (\d\d:\d\d)(?: · (.*))?$/s, (_, late, day, at, rest) => (late ? 'Overdue · ' : '')+'Expected '+(DAY[day] || day+' ')+at+(rest ? ' · '+rest.split(' · ').map(say).join(' · ') : '')],
    [/^把握：(.+)$/, (_, word) => 'Confidence: '+say(word)], [/^已暂停，恢复后约(.+)$/, (_, rest) => 'Paused; about '+lasting(rest)+' once it goes on'],
    [/^等(.+?)后(?:约([\d.]+(?:分钟|小时))|更新)$/, (_, what, rest) => 'Waiting for '+({登录:'a login', 空卡:'a GPU', 领取:'somebody to claim it', 前置条件明确:'its prerequisites'}[what] || what)+(rest ? '; then about '+lasting(rest) : '')],
    [/^(?:(.*?\d+\/\d+) ?· ?)?((?:约|明早|明天)(?: 明天)? ?(?:\d\d-\d\d ?)?\d\d:\d\d)( 交)?$/, (_, left, at, due) => (left ? count(left)+' · ' : '')+(due ? 'due ' : '')+moment(at)],
    [/^(.*?\d+\/\d+) ?· ?(已停|暂停)$/, (_, left, word) => count(left)+' · '+say(word)], [/^收图(\d+\/\d+)$/, 'images $1'], [/^已交 (\d\d:\d\d)$/, 'Delivered $1'], [/^等(.{1,12})回复$/, 'Waiting for $1 to reply'], [/^(今天|明天) (\d\d:\d\d)$/, (_, day, at) => (day === '今天' ? 'Today ' : 'Tomorrow ')+at], [/^上一轮交付 (.+)$/s, 'Last delivery $1'],
    // Patrols and capacity
    [/^巡检 · (\d+) 个超时$/, 'Patrols · $1 overdue'], [/^巡检 · 正常$/, 'Patrols · on time'], [/^上次 (.+) · 下次 (.+)$/, (_, last, next) => 'Last '+say(last)+' · Next '+say(next)], [/^流程问题 (\d+)$/, 'Flow issues $1'],
    [/^(原生观测|手动估计|档位估计|上报估计|保守上界) · (约)?(\d+%)$/, (_, kind, rough, n) => ({原生观测:'Measured', 手动估计:'Set by hand', 档位估计:'From the band', 上报估计:'Reported', 保守上界:'At most'}[kind])+' · '+(rough ? 'about ' : '')+n],
    [/^建议巡检 · (.+)$/, (_, next) => 'Suggested patrol · '+say(next)], [/^观测时间 · (.+)$/, 'Measured at $1'], [/^初始估计分工 (.+)$/, 'Starting share $1'], [/^建议分工 (.+)$/, 'Suggested share $1'], [/^(Claude|GPT|Gemini)(原生观测额度|额度估计|额度档位)$/, (_, who, words) => who+' '+say(words)],
    // Files
    [/^往后翻，还有 (\d+) 份$/, 'Turn the page: $1 more'], [/^没找到“(.*)”$/s, 'Nothing found for “$1”'], [/^已处理的报告与文件（(\d+)）$/, 'Archived reports & files ($1)'],
    // The room
    [/^(\d+) 位成员$/, (_, n) => many(n, 'member')], [/^(\d+) 条未读$/, '$1 unread'], [/^↓ 回到最新消息(?: · (\d+) 条未读)?$/, (_, n) => '↓ Latest messages'+(n ? ' · '+n+' unread' : '')], [/^有人 @ 你 · (\d+)$/, 'You were mentioned · $1'],
    [/^回复 (.+)：$/, 'Reply to $1:'], [/^回复(.+)的发言$/, 'Reply to $1'], [/^提及(.+)$/, 'Mention $1'], [/^发言者：(.+)$/, 'Posting as $1'], [/^(.+)的卡片$/, '$1’s card'], [/^查看(.+)在做什么$/, 'See what $1 is doing'], [/^(.*?)的?头像$/, (_, who) => who ? who+'’s portrait' : 'Portrait'],
    [/^查看图片 (\d+)$/, 'Open image $1'], [/^消息图片 (\d+)(?: \/ (\d+))?$/, (_, n, all) => 'Image '+n+(all ? ' of '+all : '')], [/^查看私聊图片 (\d+)$/, 'Open private image $1'], [/^私聊图片 (\d+)$/, 'Private image $1'],
    [/^(.+) (删除|撤回)了一条消息$/, (_, who, word) => who+(word === '删除' ? ' deleted a message' : ' withdrew a message')], [/^确认(删除|撤回)(?:消息|(这条消息？))?$/, (_, word, ask) => say(word)+(ask ? ' this message?' : '')], [/^消息位置将显示(删除|撤回)标记。$/, (_, word) => 'A mark will show that it was '+(word === '删除' ? 'deleted.' : 'withdrawn.')],
    [/^另有 (\d+) 次历史回应$/, 'Plus $1 older reactions'], [/^(.+)，(\d+) 人回应(，点击取消自己的回应)?$/, (_, face, n, mine) => say(face)+', '+many(n, 'reaction')+(mine ? '; click to take yours back' : '')], [/^回应 (.+)$/, (_, face) => 'React with '+say(face)],
    [/^关掉以后没点名的只归 (.+)$/, 'When off, messages that name nobody go to $1'], [/^头脑风暴关了，没点名的只归 (.+)$/, 'Brainstorm is off: messages that name nobody go to $1'],
    // The assistants at work
    [/^要你点头：(.+)$/s, (_, what) => 'Needs your yes: '+say(what)], [/^这一轮没写完：(.*)$/s, (_, why) => 'This turn did not finish: '+say(why)], [/^这台电脑上没找到 (.+)$/, '$1 was not found on this computer'], [/^(.+)（已换 (.+) 接）$/s, (_, why, who) => say(why)+' ('+who+' took over)'],
    [/^还没登录。在终端里运行 (.+) 登录一次就好；不用它的话，在设置里关掉$/, 'not signed in. Run $1 once in a terminal. If you do not use it, take it off this board in the settings'],
    [/^写的话撞了规矩，没贴出去（(.+)）$/s, 'what it wrote breaks a rule, so it was not posted ($1)'], [/^写好了，没贴进讨论室：(.+)$/s, 'the answer is written but could not be posted: $1'], [/^(.+) 挑错$/, 'Have $1 check it'],
    [/^((?:等你点头|在想|在写|在用 .+?|在(?:运行命令|读文件|改文件|写文件|搜内容|找文件|搜网页|看网页|派子代理|用技能))(?: · .+)?)$/, (_, text) => running(text)], [/^(?:(\d+) 分 )?(\d+) 秒$/, (_, m, s) => (m ? m+' min ' : '')+s+' s'],
    [/^(.+ \(\w+\)) · (已装好|这台电脑上还没装)$/, (_, name, state) => name+' · '+say(state)],
    [/^(.+?) · ((?:桌面会话|这台电脑上还没装|样板里不动手|等你点头|在想|在写|在).*)$/, (_, who, state) => who+' · '+running(state)], [/^(.+) (写好了|等你点头|没写完)$/, (_, who, state) => who+({写好了:' is done', 等你点头:' needs your yes', 没写完:' did not finish'}[state])],
    [/^(\d+) (分钟|小时|天)前$/, (_, n, unit) => (unit === '天' ? many(n, 'day') : n+UNIT[unit])+' ago'], [/^装好 (.+) 并登录一次，它就能在这里直接干活。没装也能用，桌面端照样回你。$/, 'Install $1 and sign in once, and it can work right here. Without it, its desktop app still answers you.'],
    [/^(.+) 正在写，停下来(另起一段|换到这一段)？$/, (_, who, word) => who+' is still writing. Stop it and '+(word === '另起一段' ? 'start a new chat?' : 'open this chat?')], [/^(.+)，有新消息$/, '$1, new message'],
    // Private chats
    [/^和 (.+) 单独聊$/, 'Chat with $1'], [/^给 (.+) 的私聊消息$/, 'Private message to $1'], [/^给 (.+) 发消息…$/, 'Write to $1…'], [/^换成和 (.+) 聊$/, 'Talk to $1'], [/^正在发送给 (.+)，请稍候。$/, 'Sending to $1, please wait.'], [/^我的私聊记录$/, 'My private chats'],
    // Settings and answers from the server
    [/^例如 (.+)$/, 'For example $1'], [/^本机旧提醒线为(\d+)h，后台默认24h；重新选择后同步。$/, 'This browser still has $1 h; the board uses 24 h. Choose again to match them.'], [/^密码至少 (\d+) 位：进得来的人能看到整块看板$/, 'At least $1 characters: whoever gets in sees the whole board'], [/^试错太多次，(\d+) 秒后再试$/, 'Too many tries. Wait $1 s'],
    [/^([^：]{1,8})：$/, (_, word) => say(word)+':'],
    [/^(\d+) 像素$/, '$1 pixels'], [/^([\d.]+) (分钟|小时)$/, (_, n, unit) => n+UNIT[unit]]
  ];

  function translate(text, language='en') {
    if (language !== 'en' || typeof text !== 'string' || !/[\u4e00-\u9fff，：]/.test(text)) return text;
    const trimmed = text.trim();
    let words = Object.hasOwn(english, trimmed) ? english[trimmed] : null;
    if (words == null) for (const [shape, put] of captions) if (shape.test(trimmed)) { words = trimmed.replace(shape, put); break; }
    return words == null ? text : text.replace(trimmed, () => words);
  }
  if (typeof module === 'object' && module.exports) module.exports = {translate};
  if (!root.document) return;

  const document = root.document, texts = new WeakMap(), attributes = new WeakMap(), NAMES = ['title','placeholder','aria-label','aria-valuetext','data-tape','alt'];
  // The project's own words: messages, notes, titles, records. Buttons drawn inside a message carry data-ui.
  const excluded = 'script,style,pre,code,[contenteditable],#language-switch,[data-no-i18n],#nav .brand small,h1.sr-only,.room-bubble,.room-markdown,.room-author,.room-reply-preview.is-said,.private-bubble,.private-text,.todo-what,.todo-how,.todo-item .muted,.slot .w,.rcname,.rxname,.rxtake,.dsummary,.nd>span:not(.st):not(.cnt):not(.tree-unread),.n,.tt-title,.fname,figcaption,.live-step-detail';
  const ours = element => { const own = element.closest(excluded); if (!own) return true; const ui = element.closest('[data-ui]'); return !!ui && own.contains(ui); };
  let language = null, queued = null, changed = false;
  try { language = new URL(root.location.href).searchParams.get('lang') || root.localStorage.getItem('md-language'); } catch (_) {}
  // Nobody chose yet: Chinese for a browser that lists any Chinese, English for the rest.
  const spoken = root.navigator?.languages?.length ? root.navigator.languages : [root.navigator?.language || 'zh'];
  if (!['en','zh-CN'].includes(language)) language = spoken.some(tag => /^zh/i.test(tag)) ? 'zh-CN' : 'en';

  document.documentElement.lang = language;

  function put(node) {
    const parent = node.parentElement; if (!parent || parent.closest('textarea,input') || !ours(parent)) return;
    const prior = texts.get(node), original = prior && node.data === prior.rendered ? prior.original : node.data, rendered = translate(original, language);
    texts.set(node, {original, rendered}); if (node.data !== rendered) node.data = rendered;
  }
  function label(element) {
    if (!NAMES.some(name => element.hasAttribute(name)) || !ours(element)) return;
    const memory = attributes.get(element) || {};
    for (const name of NAMES) {
      if (!element.hasAttribute(name)) continue;
      const current = element.getAttribute(name), prior = memory[name], original = prior && prior.rendered === current ? prior.original : current, rendered = translate(original, language);
      memory[name] = {original, rendered}; if (current !== rendered) element.setAttribute(name, rendered);
    }
    attributes.set(element, memory);
  }
  function apply(top) {
    if (top.nodeType === 3) return put(top);
    if (top.nodeType !== 1) return;
    label(top); for (const element of top.querySelectorAll(NAMES.map(name => '['+name+']').join())) label(element);
    const walker = document.createTreeWalker(top, root.NodeFilter.SHOW_TEXT); for (let node; (node = walker.nextNode());) put(node);
  }
  function whole() { if (document.body) apply(document.body); document.documentElement.lang = language; }
  // Only what changed is read again, so ticking clocks cost nothing.
  function schedule(records) {
    if (language !== 'en' && !changed) return;
    if (!queued) { queued = new Set(); queueMicrotask(() => { const nodes = queued; queued = null; for (const node of nodes) if (node.isConnected) apply(node); }); }
    for (const record of records) { if (record.type === 'childList') record.addedNodes.forEach(node => queued.add(node)); else if (record.type === 'attributes') label(record.target); else queued.add(record.target); }
  }
  function setLanguage(value) {
    if (!['en','zh-CN'].includes(value)) return;
    language = value; changed = true;
    try { root.localStorage.setItem('md-language', value); } catch (_) {}
    try { const url = new URL(root.location.href); url.searchParams.set('lang', value); root.history.replaceState(null, '', url); } catch (_) {}
    whole(); root.dispatchEvent(new CustomEvent('languagechange', {detail:{language}}));
  }
  function start() {
    const nav = document.getElementById('nav');
    if (nav) {
      const box = document.createElement('label'), select = document.createElement('select'); box.className = 'language-control'; select.id = 'language-switch'; select.setAttribute('aria-label', 'Language / 语言');
      for (const [value, text] of [['zh-CN','简体中文'],['en','English']]) { const option = document.createElement('option'); option.value = value; option.textContent = text; select.append(option); }
      select.value = language; select.addEventListener('change', () => setLanguage(select.value)); box.append(select);
      const narrow = root.matchMedia?.('(max-width:820px)'), home = () => (narrow?.matches && document.getElementById('settings-language') || nav).append(box);
      home(); narrow?.addEventListener?.('change', home);
    }
    whole(); new MutationObserver(schedule).observe(document.body, {subtree:true, childList:true, characterData:true, attributes:true, attributeFilter:NAMES});
  }
  // say(): interface words for places the page cannot reach, such as system dialogs and notifications.
  root.BoardI18n = Object.freeze({translate, say:text => translate(text, language), setLanguage, get language() { return language; }});
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once:true}); else start();
})(typeof window === 'object' ? window : globalThis);

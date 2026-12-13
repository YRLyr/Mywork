import json
from django.http import JsonResponse
from django.shortcuts import render, redirect
from django.views.decorators.http import require_http_methods, require_POST
from .rag.config import Config
from .rag.engine import run


@require_http_methods(["GET", "POST"])
def assistant(request):
    result=request.session.get("rag_last_result")
    question=""
    config_error=False
    try:
        config=Config.read()
        missing=list(dict.fromkeys(config.missing()+(
            config.missing(True) if config.retrieval=="vector" else [])))
        if request.method=="POST":
            question=request.POST.get("question","")
            result=run(question,config=config)
            # 隐私拦截后不把原始输入重新渲染。
            if result.get("error_code")=="privacy_rejected":
                question=""
            # POST后转为GET，刷新结果页不会再次请求收费接口。
            # 会话仅保存显示需要的脱敏结果，不保存原始输入、Prompt或原始响应。
            request.session["rag_last_result"]={key:result[key] for key in (
                "status","message","answer","ranked","error_code","retrieval_notice") if key in result}
            return redirect("station:assistant")
    except ValueError:
        config_error=True;missing=["配置值无效，请检查本机实验5配置。"]
    return render(request,"station/assistant.html",{
        "active":"assistant","title":"问题件助手","page_kicker":"知识辅助",
        "page_description":"先查规则，再给建议；正式登记由你确认。",
        "question":question,"result":result,"missing":missing,"config_error":config_error})


@require_POST
def answer_api(request):
    if len(request.body)>12000:
        return JsonResponse({"status":"error","message":"请求过长。"},status=400)
    try:
        payload=json.loads(request.body)
        if not isinstance(payload,dict) or set(payload)!={"question"} or not isinstance(payload["question"],str):
            raise ValueError()
        result=run(payload["question"])
    except (ValueError,UnicodeError):
        return JsonResponse({"status":"error","message":"请提交仅含question字符串字段的JSON，并检查本机配置。"},status=400)
    # 仅返回结果与片段；完整Prompt及raw_response由本机CLI保存，不下发浏览器。
    result.pop("messages",None);result.pop("raw_response",None)
    return JsonResponse(result,status=503 if result["status"]=="unavailable" else 400 if result["status"]=="error" else 200,json_dumps_params={"ensure_ascii":False})

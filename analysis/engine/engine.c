/* The few calls analysis.py makes into QuickJS. Strings are UTF-8 in and out.
   An engine belongs to the thread that made it. */
#include <string.h>
#include <stdlib.h>
#include "quickjs.h"

#define API __declspec(dllexport)

typedef struct { JSRuntime *rt; JSContext *ctx; volatile int stop; char *last; } Engine;

static int interrupted(JSRuntime *rt, void *opaque) { return ((Engine *)opaque)->stop; }

/* Keeps `value` (or the exception behind it) as the engine's last string. */
static int keep(Engine *e, JSValue value) {
    int failed = JS_IsException(value);
    if (failed) { value = JS_GetException(e->ctx); }
    const char *text = JS_ToCString(e->ctx, value);
    free(e->last);
    e->last = _strdup(text ? text : "");
    if (text) JS_FreeCString(e->ctx, text);
    JS_FreeValue(e->ctx, value);
    return failed;
}

API Engine *engine_new(void) {
    Engine *e = calloc(1, sizeof *e);
    if (!e) return NULL;
    e->rt = JS_NewRuntime();
    e->ctx = e->rt ? JS_NewContext(e->rt) : NULL;
    if (!e->ctx) { if (e->rt) JS_FreeRuntime(e->rt); free(e); return NULL; }
    JS_SetInterruptHandler(e->rt, interrupted, e);
    return e;
}

API void engine_free(Engine *e) {
    free(e->last); JS_FreeContext(e->ctx); JS_FreeRuntime(e->rt); free(e);
}

/* Makes the call that is running fail; safe from any thread. */
API void engine_stop(Engine *e, int stop) { e->stop = stop; }

/* 0 when it worked. engine_last() is then the result, or else what went wrong. */
API int engine_eval(Engine *e, const char *code, const char *name) {
    return keep(e, JS_Eval(e->ctx, code, strlen(code), name, JS_EVAL_TYPE_GLOBAL));
}

API int engine_call(Engine *e, const char *function, const char *a, const char *b) {
    JSContext *ctx = e->ctx;
    JSValue global = JS_GetGlobalObject(ctx), f = JS_GetPropertyStr(ctx, global, function);
    JSValue args[2];
    args[0] = JS_NewString(ctx, a); args[1] = JS_NewString(ctx, b);
    int failed = keep(e, JS_Call(ctx, f, global, 2, args));
    JS_FreeValue(ctx, args[0]); JS_FreeValue(ctx, args[1]);
    JS_FreeValue(ctx, f); JS_FreeValue(ctx, global);
    return failed;
}

API const char *engine_last(Engine *e) { return e->last; }

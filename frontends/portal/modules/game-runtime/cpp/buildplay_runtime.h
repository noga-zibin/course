#ifndef BUILDPLAY_RUNTIME_H
#define BUILDPLAY_RUNTIME_H
#ifdef __cplusplus
extern "C" {
#endif
// Caller owns the returned string and must release it with bp_runtime_free.
char *bp_runtime_evaluate(const char *source, int *failed);
char *bp_runtime_evaluate_with_timeout(const char *source, int *failed, int timeout_ms);
void bp_runtime_free(char *result);
#ifdef __cplusplus
}
#endif
#endif

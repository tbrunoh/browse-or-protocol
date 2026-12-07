# H4: linear mixed model of log served HTML markup tokens, crossed random effects for platform and country, language fixed.
suppressMessages(library(lme4))
d <- read.csv("h4.csv"); d$lang <- relevel(factor(d$lang), ref = "en")
ctl <- lmerControl(calc.derivs = FALSE)
m <- lmer(y ~ lang + (1 | platform) + (1 | cc), data = d, REML = TRUE, control = ctl)
shares <- function(fit) {
  vc <- as.data.frame(VarCorr(fit)); vp <- vc$vcov[vc$grp == "platform"]; vcc <- vc$vcov[vc$grp == "cc"]
  vl <- var(as.vector(model.matrix(fit) %*% fixef(fit))); vr <- vc$vcov[vc$grp == "Residual"]
  tot <- vp + vcc + vl + vr
  c(ratio = vp / (vcc + vl), platform = vp / tot, country = vcc / tot, language = vl / tot)
}
est <- shares(m); print(est)
set.seed(20261206)
bt <- bootMer(m, shares, nsim = as.integer(Sys.getenv("NSIM", "200")), type = "parametric", use.u = FALSE, parallel = "multicore", ncpus = as.integer(Sys.getenv("NCPU", "4")))
r <- bt$t[, "ratio"]
out <- list(n = nrow(d), platforms = length(unique(d$platform)), countries = length(unique(d$cc)), languages = length(unique(d$lang)),
            estimate = as.list(est), ratio_ci95 = unname(quantile(r, c(.025, .975), na.rm = TRUE)),
            p = (sum(r <= 1, na.rm = TRUE) + 1) / (sum(!is.na(r)) + 1),
            pass = unname(est["ratio"] >= 2 && quantile(r, .025, na.rm = TRUE) > 1),
            by_set = lapply(split(d, d$set_name), function(s) as.list(shares(lmer(y ~ lang + (1 | platform) + (1 | cc), data = s, control = ctl)))))
writeLines(jsonlite::toJSON(out, auto_unbox = TRUE, digits = 6, pretty = TRUE), "h4_results.json"); print(out[c("estimate", "ratio_ci95", "p", "pass")])

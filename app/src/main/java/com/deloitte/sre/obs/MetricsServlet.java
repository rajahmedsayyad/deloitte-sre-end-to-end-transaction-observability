package com.deloitte.sre.obs;

import jakarta.servlet.http.HttpServlet;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;

/**
 * Prometheus exposition endpoint (/metrics).
 */
public class MetricsServlet extends HttpServlet {

    @Override
    protected void doGet(HttpServletRequest req, HttpServletResponse res) throws IOException {
        res.setStatus(HttpServletResponse.SC_OK);
        res.setContentType("text/plain; version=0.0.4; charset=utf-8");
        res.getWriter().write(AppMetricsRegistry.getInstance().renderPrometheusText());
    }
}

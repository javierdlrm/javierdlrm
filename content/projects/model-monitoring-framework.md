---
title: Model Monitoring Framework
date: 2020-03-10 00:00:00
repo_link: https://github.com/javierdlrm/model-monitoring
description: Framework for monitoring machine learning models on Spark Structured Streaming.
tags:
    - model-monitoring
    - drift-detection
    - spark
    - streaming
draft: true
---

A framework, written in Scala, for monitoring machine learning models on Spark Structured Streaming. Monitoring jobs are pipelines made of reusable stages:

- **Windows:** group inference data by time, with configurable duration, slide and watermark delay.
- **Statistics:** compute simple, compound and multi-feature statistics over each window.
- **Outliers:** compare statistics with a baseline using thresholds.
- **Drift:** compare feature distributions with a baseline using the Wasserstein distance, or the Kullback-Leibler or Jensen-Shannon divergence.

**Related:** [Scalable Architecture for Automating Machine Learning Model Monitoring](/research/2020-07-01-scalable-architecture-for-automating-ml-model-monitoring/)

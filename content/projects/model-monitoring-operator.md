---
title: Model Monitoring Operator
date: 2020-05-29 00:00:00
repo_link: https://github.com/javierdlrm/model-monitoring-operator
description: Kubernetes operator for ML model monitoring with Spark Structured Streaming, Kafka and the Model Monitoring framework.
tags:
    - model-monitoring
    - kfserving
    - spark
    - streaming
draft: true
---

A Kubernetes operator, written in Go, that monitors machine learning models served with KFServing.

Given a Model Monitor resource, the operator deploys:

- An [inference logger](https://github.com/javierdlrm/inference-logger) that enriches the model's requests and responses and forwards them to Kafka.
- A Spark job that consumes those logs and analyses them with the [Model Monitoring Framework](/projects/model-monitoring-framework/).

**Related:** [Scalable Architecture for Automating Machine Learning Model Monitoring](/research/2020-07-01-scalable-architecture-for-automating-ml-model-monitoring/)

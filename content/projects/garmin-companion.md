---
title: Garmin Companion
date: 2026-06-04 00:00:00
repo_link: https://github.com/javierdlrm/garmin-companion
description: Personal training-readiness, stress-anomaly and recovery ML system powered by Garmin data, built end to end on Hopsworks.
tags:
    - hopsworks
    - feature-store
    - ml-systems
    - python
draft: true
---

A personal machine learning system that turns wearable data (sleep, heart rate variability, resting heart rate, stress, Body Battery and workouts) into one daily training recommendation, with the reasons behind it.

Three models work together behind that recommendation:

- **Readiness:** is today a hard, easy or recovery day?
- **Stress anomaly:** is my stress pattern unusual for this time of day?
- **Recovery time:** how long until I'm recovered after a workout?

It is built end to end on [Hopsworks](https://www.hopsworks.ai/), from feature pipelines and feature views to the model registry and a single KServe deployment.

*This is a personal monitoring system, not medical advice.*

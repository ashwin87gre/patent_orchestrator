"""Reusable test summaries for description generation evaluation.

These are realistic patent-style "Summary of the Invention" sections.
The first entry is a real output from the patent_summary_generation_service
on idea index 2 (the 360-degree laptop hinge); the rest are hand-written.
"""

TEST_SUMMARIES = [
    # 0 - hardware (real output of the summary service on the 360-deg laptop hinge idea)
    (
        "The present invention relates to the field of portable computing devices, "
        "specifically addressing the need for enhanced flexibility and usability in laptop "
        "designs. In the prior art, traditional laptop hinges typically allow only limited "
        "movement, restricting the device's functionality and user experience. This "
        "invention introduces a novel hinge mechanism for laptops, enabling a full "
        "360-degree rotation of the screen.\n\n"
        "The invention comprises a laptop hinge mechanism that enables a full 360-degree "
        "rotation of the screen, thereby offering a wide range of usage modes. This hinge "
        "design allows the laptop to transform into various configurations, including "
        "tablet, tent, and stand modes. By incorporating this mechanism, the laptop gains "
        "the versatility to adapt to different user preferences and scenarios.\n\n"
        "The principal novel features of this invention lie in its ability to provide a "
        "secure and stable rotation mechanism that locks into specific positions. In one "
        "embodiment, the hinge incorporates a series of locking mechanisms that engage at "
        "predetermined angles, corresponding to the desired usage modes. This ensures the "
        "laptop remains stable and secure in each configuration."
    ),

    # 1 - consumer / IoT - smart umbrella
    (
        "The present invention relates to umbrella apparatuses, and more particularly to a "
        "self-deploying umbrella configured to detect precipitation and open automatically "
        "without user actuation. In the prior art, umbrellas require manual deployment, "
        "which is inconvenient when a user's hands are occupied or when the user is unaware "
        "that precipitation has begun.\n\n"
        "The invention comprises an umbrella having a canopy, a collapsible frame, a handle, "
        "and a precipitation sensor disposed on the handle. The precipitation sensor is "
        "operatively coupled to an actuator that, upon detection of moisture, releases a "
        "spring-biased latch and causes the frame to deploy the canopy.\n\n"
        "In one embodiment, the precipitation sensor comprises an electrically conductive "
        "trace that detects a change in resistance when water bridges the trace, causing a "
        "controller to energise the actuator. The principal novel feature is the integration "
        "of the precipitation sensor and automatic deployment mechanism within the handle "
        "of the umbrella, providing hands-free deployment in response to environmental "
        "conditions."
    ),

    # 2 - medical - glucose contact lens
    (
        "The present invention relates to non-invasive physiological monitoring, and more "
        "particularly to a contact lens configured to measure glucose concentration in tear "
        "fluid and to provide an indication when the wearer's blood glucose is trending "
        "low. Existing continuous glucose monitors typically require subcutaneous sensors, "
        "which are invasive and limit patient comfort.\n\n"
        "The invention comprises a contact lens having a substrate, an electrochemical "
        "glucose sensor embedded within the substrate, a power-harvesting element, and a "
        "wireless transmitter. The glucose sensor produces a signal proportional to the "
        "glucose concentration in tear fluid. The transmitter conveys the signal to an "
        "external device, which compares successive readings against a programmable "
        "threshold and generates an alert upon detection of a downward trend.\n\n"
        "In one embodiment, the power-harvesting element comprises a photovoltaic cell that "
        "supplies operating power to the sensor and transmitter. The principal novel "
        "feature is the combination of in-lens electrochemical glucose sensing with trend "
        "analysis performed at an external device, enabling the wearer to receive timely "
        "warning of hypoglycaemia without an indwelling sensor."
    ),
]

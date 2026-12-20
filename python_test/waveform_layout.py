"""Place the legend and a short, centered subcaption below each waveform.

Explanatory notes belong to the numbered caption in the manuscript. Panels
in the same row share a caption baseline even if their legends differ.
"""

from collections import defaultdict

from matplotlib.legend import Legend


def arrange(fig):
    """Leave traces, event markers, axis limits and twin axes intact."""
    groups = defaultdict(list)
    for ax in fig.axes:
        spec = ax.get_subplotspec()
        key = (spec.rowspan.start, spec.rowspan.stop, spec.colspan.start, spec.colspan.stop)
        groups[key].append(ax)
    grid = fig.axes[0].get_subplotspec().get_gridspec()
    rows, cols = grid.nrows, grid.ncols
    assert all(b-a == 1 for a, b, _, _ in groups), "Subplots spanning multiple rows are unsupported"
    width, original_height = fig.get_size_inches()
    left = .85
    # Reserve room for a secondary y-axis in the gutter when its panel
    # has a neighbour to the right, or in the outside margin otherwise.
    twin_ends = {key[3] for key, axes in groups.items() if len(axes)>1}
    right = .85 if cols in twin_ends else .22
    gap = .88 if cols>1 else 0.
    if any(end < cols for end in twin_ends):
        gap += .68
    column_width = (width-left-right-gap*(cols-1))/cols
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    plans = {}
    legend_style = dict(fontsize=8.5, frameon=False, columnspacing=1.25, borderaxespad=0)
    for index, (key, axes) in enumerate(sorted(groups.items())):
        span = key[3]-key[2]
        panel_width = span*column_width + (span-1)*gap
        caption = axes[0].get_label()
        assert caption.startswith(f"({chr(97+index)}) "), caption
        handles, labels = [], []
        for ax in axes:
            legend = ax.get_legend()
            if legend is not None:
                handles.extend(legend.legend_handles)
                labels.extend(item.get_text() for item in legend.get_texts())
                legend.remove()
            assert not ax.texts, "Put explanatory notes in the manuscript caption"
        legend_height = 0.
        columns = 1
        if handles:
            # Prefer two balanced rows to a three-plus-one key in a narrow panel.
            max_columns = 2 if cols > 1 and len(handles) == 4 else 3
            for columns in range(min(max_columns, len(handles)), 0, -1):
                trial = Legend(axes[0], handles, labels, ncols=columns, **legend_style)
                box = trial.get_window_extent(renderer)
                if box.width <= panel_width*fig.dpi-6:
                    legend_height = box.height/fig.dpi
                    break
            else:
                raise ValueError("A legend label is wider than its subplot")
        data_height = max(1.0, axes[0].get_position().height*original_height)
        plans[key] = dict(axes=axes, caption=caption, handles=handles, labels=labels,
                          columns=columns, legend_height=legend_height,
                          data_height=data_height, panel_width=panel_width)
    row_data = [max(p["data_height"] for k, p in plans.items() if k[0] == r) for r in range(rows)]
    row_legend = [max(p["legend_height"] for k, p in plans.items() if k[0] == r) for r in range(rows)]
    label_space, caption_space, row_gap, outer = .53, .28, .30, .12
    height = sum(row_data)+sum(row_legend)+rows*(label_space+caption_space)+(rows-1)*row_gap+2*outer
    fig.set_size_inches(width, height)
    top = height-outer
    information, data_axes, panel_reports = [], [], []
    for r in range(rows):
        bottom = top-row_data[r]
        legend_top = bottom-label_space
        caption_top = legend_top-row_legend[r]
        for key, p in plans.items():
            if key[0] != r:
                continue
            x = left+key[2]*(column_width+gap)
            panel_width = p["panel_width"]
            for ax in p["axes"]:
                ax.set_position((x/width, bottom/height, panel_width/width, row_data[r]/height))
                data_axes.append(ax)
            center = (x+panel_width/2)/width
            if p["handles"]:
                legend = fig.legend(p["handles"], p["labels"], ncols=p["columns"],
                                    loc="upper center", bbox_to_anchor=(center, legend_top/height),
                                    **legend_style)
                information.append(legend)
            caption = fig.text(center, (caption_top-caption_space/2)/height,
                               p["caption"], va="center", ha="center", fontsize=10)
            information.append(caption)
            panel_reports.append({"row": r+1, "column": key[2]+1, "subcaption": p["caption"],
                                  "legend_labels": p["labels"], "legend_columns": p["columns"]})
            if key[3]-key[2] > 1:
                panel_reports[-1]["column_span"] = key[3]-key[2]
        top = caption_top-caption_space-row_gap
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    for artist in information:
        box = artist.get_window_extent(renderer)
        assert fig.bbox.fully_contains(*box.min) and fig.bbox.fully_contains(*box.max), "Clipped legend or subcaption"
        for ax in data_axes:
            assert not box.overlaps(ax.get_tightbbox(renderer)), "Legend or subcaption overlaps data or axes"
    for a, artist in enumerate(information):
        for other in information[a+1:]:
            assert not artist.get_window_extent(renderer).overlaps(other.get_window_extent(renderer)), "Legend or subcaption overlap"
    return {"passed": True, "legend_and_subcaption_below_plot": True,
            "information_items_checked": len(information), "panels": panel_reports,
            "figure_size_inches": [round(width, 3), round(height, 3)]}
